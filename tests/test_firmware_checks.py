"""Static contract checks for xiao/buddy_workout firmware (architecture.md §3, §8, §12)."""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FW_DIR = REPO_ROOT / "xiao" / "buddy_workout"


def test_web_bundle_header_is_in_sync():
    dist_h = REPO_ROOT / "workout" / "web" / "dist" / "web_bundle.h"
    fw_h = FW_DIR / "web_bundle.h"
    assert dist_h.read_bytes() == fw_h.read_bytes(), "xiao/buddy_workout/web_bundle.h is out of sync with workout/web/dist/web_bundle.h"


def test_firmware_architecture_invariants():
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    store = (FW_DIR / "buddy_store.h").read_text(encoding="utf-8")
    web = (FW_DIR / "buddy_web.h").read_text(encoding="utf-8")

    # Boot order & memory reserve (§3)
    assert "FB_INTERNAL_RESERVE = 64 * 1024" in ino
    assert ino.index("WiFi.mode(WIFI_STA)") < ino.index("FB_INTERNAL_RESERVE")

    # LittleFS strictly mounted by label "spiffs" (§3, §8)
    assert 'LittleFS.begin(true, "/fs", 8, "spiffs")' in store

    # Core 1 httpd config (§3)
    assert "cfg.core_id = 1;" in web
    assert "cfg.task_priority = 2;" in web
    assert "cfg.max_open_sockets = 4;" in web

    # Security & API invariants (§12): no DELETE, no CORS, 503 Retry-After write gate
    assert "HTTP_DELETE" not in web
    assert "Access-Control-Allow-Origin" not in web
    assert "503 Service Unavailable" in web
    assert 'httpd_resp_set_hdr(req, "Retry-After", "6")' in web
    assert "X-Buddy-Key" in web
    assert "/api/react" in web
