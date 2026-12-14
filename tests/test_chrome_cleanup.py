"""Chrome hygiene (box disk rule): every Chrome the tests launch gets its own temp --user-data-dir and is always killed and its
profile removed, on success, on a throw before the script's try/finally, on process.exit and on a timeout. The autouse
`chrome_profile_root` fixture in conftest.py ALSO asserts, after every test, that no profile directory or Chrome process is left."""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

import chrome_util

TESTS = Path(__file__).resolve().parent


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:   # a zombie is not running
        return Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] != "Z"
    except OSError:
        return False


def _run_node(body: str) -> tuple[subprocess.CompletedProcess, dict]:
    script = (
        "const { launchChrome } = require(process.env.BUDDY_CHROME_HELPER);\n"
        "const fs = require('fs'); const sleep = ms => new Promise(r => setTimeout(r, ms));\n"
        "(async () => {\n" + body + "\n})().catch(e => { console.error(e.message); process.exit(1); });\n")
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, env=dict(os.environ))
    line = next((ln for ln in res.stdout.splitlines() if ln.startswith("{")), "{}")
    return res, json.loads(line)


NEEDS_CHROME = pytest.mark.skipif(not __import__("shutil").which("google-chrome"), reason="google-chrome not available")


@NEEDS_CHROME
@pytest.mark.parametrize("how", ["finally", "throw-before-try", "process-exit", "uncaught"])
def test_node_launcher_always_removes_profile_and_kills_chrome(how: str, chrome_profile_root: Path):
    announce = "console.log(JSON.stringify({ pid: c.pid, dir: c.profileDir }));\nawait sleep(1500);   // let Chrome write into its profile\n"
    body = {
        "finally": "const c = launchChrome(); try {\n" + announce + "} finally { c.cleanup(); }",
        "throw-before-try": "const c = launchChrome();\n" + announce + "throw new Error('devtools never came up');",   # no try/finally at all
        "process-exit": "const c = launchChrome();\n" + announce + "process.exit(3);",
        "uncaught": "const c = launchChrome();\n" + announce + "setTimeout(() => { throw new Error('boom'); }, 0); await sleep(500);",
    }[how]
    res, info = _run_node(body)
    assert info.get("pid") and info.get("dir"), res.stdout + res.stderr
    assert Path(info["dir"]).parent == chrome_profile_root          # the profile lives under this test's root, never in the repo or ~
    assert not Path(info["dir"]).exists(), "profile directory left behind"
    for _ in range(40):
        if not _alive(info["pid"]):
            break
        time.sleep(0.05)
    assert not _alive(info["pid"]), "Chrome still running"
    assert not chrome_util.chrome_procs_using(str(chrome_profile_root))
    assert list(chrome_profile_root.iterdir()) == []


@NEEDS_CHROME
def test_two_chromes_get_two_profiles_and_both_are_removed(chrome_profile_root: Path):
    res, info = _run_node(
        "const a = launchChrome(), b = launchChrome(); try {\n"
        "console.log(JSON.stringify({ pid: a.pid, dir: a.profileDir, dir2: b.profileDir }));\n"
        "await sleep(1200);\n} finally { a.cleanup(); b.cleanup(); }")
    assert info["dir"] != info["dir2"]
    assert not Path(info["dir"]).exists() and not Path(info["dir2"]).exists()
    assert list(chrome_profile_root.iterdir()) == []


@NEEDS_CHROME
def test_python_dump_dom_cleans_up_on_success_and_on_timeout(chrome_profile_root: Path):
    # a server that accepts and never answers: --dump-dom hangs, the timeout fires, and cleanup must still happen
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(8)
    held = []
    stop = threading.Event()

    def accept():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                held.append(srv.accept()[0])
            except OSError:
                pass

    th = threading.Thread(target=accept, daemon=True); th.start()
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            chrome_util.dump_dom(f"http://127.0.0.1:{srv.getsockname()[1]}/", timeout=3)
    finally:
        stop.set(); th.join(2)
        for c in held:
            c.close()
        srv.close()
    assert list(chrome_profile_root.iterdir()) == [], "profile left after a timeout"
    assert not chrome_util.chrome_procs_using(str(chrome_profile_root))
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            b = b"<!doctype html><title>ok</title>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def log_message(self, *a):
            pass

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        out = chrome_util.dump_dom(f"http://127.0.0.1:{web.server_address[1]}/", timeout=20)
    finally:
        web.shutdown(); web.server_close()
    assert out.returncode == 0 and "<title>ok</title>" in out.stdout
    assert list(chrome_profile_root.iterdir()) == []


def test_no_test_launches_chrome_outside_the_helpers():
    """Static guard: Chrome is only ever started through chrome_helper.cjs / chrome_util.py (own profile, killed in finally)."""
    allowed = {"chrome_util.py", "chrome_helper.cjs", "chrome_dump_dom.cjs", "test_chrome_cleanup.py"}
    for f in sorted(TESTS.glob("*.py")) + sorted(TESTS.glob("*.cjs")) + sorted(TESTS.glob("*.mjs")):
        if f.name in allowed:
            continue
        txt = f.read_text()
        assert not re.search(r"spawn\(\s*['\"]google-chrome", txt), f"{f.name} spawns Chrome directly"
        assert not re.search(r"[\"']google-chrome[\"']\s*,\s*[\"']--", txt), f"{f.name} starts Chrome directly"
        assert "chrome.kill(" not in txt, f"{f.name} kills Chrome without removing its profile"


def test_every_chrome_launch_in_the_launcher_has_its_own_user_data_dir():
    cjs = (TESTS / "chrome_helper.cjs").read_text()
    assert "--user-data-dir=" in cjs and "mkdtemp" in cjs and "process.on('exit'" in cjs
    py = (TESTS / "chrome_util.py").read_text()
    assert "BUDDY_CHROME_PROFILE_ROOT" in py and "mkdtemp" in py and "rmtree" in py and "finally" in py
