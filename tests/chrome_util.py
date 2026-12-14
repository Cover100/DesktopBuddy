"""Headless-Chrome helpers for the tests: every Chrome gets its own temp --user-data-dir, is killed (whole process group)
and its profile removed in a finally block, including on failure or timeout. Only directories created here are removed."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPER_CJS = HERE / "chrome_helper.cjs"
DUMP_DOM_CJS = HERE / "chrome_dump_dom.cjs"


def profile_root() -> str:
    """Where this run's Chrome profiles go (the pytest fixture points it at a per-test temp dir)."""
    return os.environ.get("BUDDY_CHROME_PROFILE_ROOT") or tempfile.gettempdir()


def chrome_procs_using(path: str) -> list[int]:
    """PIDs of live processes (other than this one) whose command line mentions path: leaked Chromes using a profile under it."""
    out = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if path in cmd and "chrome" in cmd:
            out.append(int(p.name))
    return out


def dump_dom(url: str, timeout: float = 20) -> subprocess.CompletedProcess:
    """The DOM of url, read through chrome_dump_dom.cjs (own Chrome, own temp profile). On every exit path (success, failure,
    timeout) the node process is stopped, any Chrome still using the profile is killed, and the profile is removed."""
    root = tempfile.mkdtemp(prefix="buddy-chrome-root-", dir=profile_root())
    env = dict(os.environ, BUDDY_CHROME_PROFILE_ROOT=root, BUDDY_CHROME_HELPER=str(HELPER_CJS))
    proc = None
    try:
        proc = subprocess.Popen(["node", str(DUMP_DOM_CJS), url], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                env=env, start_new_session=True)
        out, err = proc.communicate(timeout=timeout)
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)   # node's SIGTERM handler runs its exit hook (kills Chrome, removes the profile)
                proc.wait(timeout=5)
            except Exception:
                pass
        for pid in chrome_procs_using(root):          # belt and braces: nothing may keep using the profile
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(root, ignore_errors=True)
