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

    # Non-vacuous boot order inside void setup() (§3)
    setup_body = ino.split("void setup()", 1)[1].split("static void handleVoice", 1)[0]
    assert "FB_INTERNAL_RESERVE = 64 * 1024" in ino
    assert setup_body.index("WiFi.mode(WIFI_STA)") < setup_body.index("FB_INTERNAL_RESERVE")
    assert setup_body.index("FB_INTERNAL_RESERVE") < setup_body.index("storeInit(")
    assert setup_body.index("storeInit(") < setup_body.index("startHttpServer()")
    assert setup_body.index("startHttpServer()") < setup_body.index("startWifiNonBlocking()")

    # LittleFS strictly mounted by label "spiffs" with non-formatting default (§3, §8)
    assert 'LittleFS.begin(false, "/fs", 8, "spiffs")' in store
    assert 'LittleFS.begin(true, "/fs", 8, "spiffs")' in store

    # Core 1 httpd config + LRU purge + timeouts (§3)
    assert "cfg.core_id = 1;" in web
    assert "cfg.task_priority = 2;" in web
    assert "cfg.max_open_sockets = 4;" in web
    assert "cfg.lru_purge_enable = true;" in web
    assert "cfg.max_uri_handlers = 20;" in web

    # Security & reliability invariants (§12)
    assert "HTTP_DELETE" not in web
    assert "Access-Control-Allow-Origin" not in web
    assert "503 Service Unavailable" in web
    assert 'httpd_resp_set_hdr(req, "Retry-After", "6")' in web
    assert "X-Buddy-Key" in web
    assert "/api/react" in web
    assert 'if (!g_softap_active) return sendJson(req, "403 Forbidden"' in web
    assert "buddy123" not in web
    assert "generateSoftApPass(" in web
    assert "SOFTAP_TIMEOUT_MS" in web
    assert "408 Request Timeout" in web
    assert "g_pair_pin" not in web.split("loadNvsConfig")[1].split("saveWifiCreds")[0].split("Serial.printf")[-1]
    assert "BUDDY_WIFI_SSID" in web
