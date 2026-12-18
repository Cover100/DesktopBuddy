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
    setup_body = ino.split("void setup()", 1)[1].split("static void handleReactions", 1)[0]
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
    assert "cfg.max_uri_handlers = 24;" in web

    # Security & reliability invariants (§12)
    # History delete is the only DELETE route (paired key, exact /api/log path); months stay non-deletable
    assert web.count("HTTP_DELETE") == 1 and '{"/api/log",    HTTP_DELETE, hLogDelete,' in web
    assert "Access-Control-Allow-Origin" not in web
    assert "503 Service Unavailable" in web
    # write-gate 503s: OTA (Retry-After 30) and compacting (Retry-After 3); the voice gate (Retry-After 6) is gone
    assert 'httpd_resp_set_hdr(req, "Retry-After", "30")' in web and 'httpd_resp_set_hdr(req, "Retry-After", "3")' in web
    assert "voice_listening" not in web
    assert "X-Buddy-Key" in web
    assert "/api/react" in web
    assert 'if (!g_softap_active) return sendJson(req, "403 Forbidden"' in web
    assert "buddy123" not in web
    assert "generateSoftApPass(" in web
    assert "SOFTAP_TIMEOUT_MS" in web
    assert "408 Request Timeout" in web
    assert "g_pair_pin" not in web.split("loadNvsConfig")[1].split("saveWifiCreds")[0].split("Serial.printf")[-1]
    assert "BUDDY_WIFI_SSID" in web


# ---------------- Slice 4: LCD HUD (/api/buddy) ----------------
import re
import shutil
import subprocess


def _func_body(src: str, name: str) -> str:
    start = src.index(name)
    i = src.index("{", start)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
    raise AssertionError(f"unterminated body for {name}")


def test_route_count_within_max_uri_handlers():
    web = (FW_DIR / "buddy_web.h").read_text(encoding="utf-8")
    routes = _func_body(web, "static void startHttpServer()").split("const httpd_uri_t routes[] = {", 1)[1]
    n = len(re.findall(r'^\s*\{"/[^"]*",\s*HTTP_[A-Z]+,', routes, re.M))
    max_h = int(re.search(r"cfg\.max_uri_handlers = (\d+);", web).group(1))
    assert max_h == 24
    assert 19 <= n <= max_h, f"{n} routes registered but max_uri_handlers={max_h} (extra routes fail silently)"
    for method in ("HTTP_POST", "HTTP_GET", "HTTP_PUT"):
        assert re.search(r'\{"/api/buddy",\s*' + method, routes), method


def test_buddy_handlers_only_enqueue_and_use_write_gate():
    web = re.sub(r"//[^\n]*", "", (FW_DIR / "buddy_web.h").read_text(encoding="utf-8"))   # code only
    # buddy_web.h is included before tft/fb exist: no handler can draw
    assert not re.search(r"\btft\b", web)
    assert not re.search(r"\bfb\b", web)
    post = _func_body(web, "static esp_err_t hBuddyPost(")
    put = _func_body(web, "static esp_err_t hBuddyPut(")
    get = _func_body(web, "static esp_err_t hBuddyGet(")
    for body in (post, put, get):
        assert not re.search(r"\b(tft|fb|renderBlobs|blit|fillPoly|startMood)\b", body)
        assert body.lstrip("{ \n").startswith("if (!requireAuth(req)) return ESP_OK;")   # paired key first
    # order: auth -> 503 write gate -> validate (400) -> enqueue
    assert post.index("requireAuth(req)") < post.index("checkWriteGate(req, false)") < post.index("hudParseEvent(") < post.index("xQueueSend(g_hud_queue")
    assert '"400 Bad Request", "{\\"err\\":\\"bad_event\\"}"' in post
    assert put.index("requireAuth(req)") < put.index("checkWriteGate(req, false)") < put.index("hudApplySettings(")
    assert "g_hud_queue" in web and "portENTER_CRITICAL(&g_hud_mux)" in web


def test_loop_drains_hud_queue_and_rest_outranks_cheer():
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    assert "g_hud_queue = xQueueCreate(HUD_QUEUE_LEN, sizeof(HudEvent));" in ino
    setup_body = ino.split("void setup()", 1)[1].split("static void handleReactions", 1)[0]
    assert setup_body.index("g_hud_queue = xQueueCreate") < setup_body.index("startHttpServer()")
    assert "loadHudSettings();" in setup_body
    loop_body = ino.split("void loop()", 1)[1]
    assert loop_body.index("drawInfoOverlay()") < loop_body.index("hudDrainEvents(now)") < loop_body.index("renderBlobs(")
    drain = _func_body(ino, "static void hudDrainEvents(")
    assert "xQueueReceive(g_hud_queue, &ev, 0)" in drain
    # N-R2: the latest-rest slot is drained after the queue, under the HUD spinlock
    assert drain.index("xQueueReceive(") < drain.index("hudRestSlotTake(") and "portENTER_CRITICAL(&g_hud_mux)" in drain
    drain = _func_body(ino, "static void hudApplyEvent(")
    upd = _func_body(ino, "static bool hudUpdate(")
    assert "listening" not in upd   # voice removed: nothing outranks the rest overlay any more
    assert upd.index("if (restActive && !hudRestOverlayDeferred(") < upd.index("hudNudgeDue(")
    # PR before a rest: rest_start keeps a playing PR cheer (clock already running), set-done is cancelled
    assert "if (cheerKind != 2) hudCancelCheer();" in drain
    assert "hudLocalFromEpoch(" in upd and "g_time_ok" in upd


def test_hud_pure_logic_host_unit_tests():
    gcc = shutil.which("gcc")
    if not gcc:
        import pytest
        pytest.skip("gcc not available")
    src = REPO_ROOT / "tests" / "host" / "hud_logic_test.c"
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        exe = Path(td) / "hud_test"
        subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-o", str(exe), str(src)], check=True)
        res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "HUD_HOST_TEST_OK" in res.stdout


def test_slice5_hud_followups_rest_slot_and_next_line():
    """Slice 4 follow-ups N-R2 (rest events survive a full queue) and N-R4 (Next: line fits 320 px)."""
    web = (FW_DIR / "buddy_web.h").read_text(encoding="utf-8")
    post = _func_body(web, "static esp_err_t hBuddyPost(")
    assert "pdMS_TO_TICKS(20)" not in post
    assert post.index("xQueueSend(g_hud_queue, &ev, 0)") < post.index("hudRestOverflow(ev.type)") < post.index("hudRestSlotStore(")
    assert "portENTER_CRITICAL(&g_hud_mux)" in post
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    line = _func_body(ino, "static void hudNextLine(")
    assert "hudFitNext(nm, HUD_NEXT_MAX_PX, &ell)" in line and "tft.setTextSize(2)" in line
    assert '"Next: %s"' not in ino and ino.count("hudNextLine(") == 3


# ---------------- Voice (ESP-SR) removal ----------------
def test_voice_removed_from_buddy_workout_and_custom_partitions():
    """Sage remove-voice spec §1.6 / §5: no ESP-SR left in buddy_workout, custom partition table per §2.3."""
    pat = re.compile(r"ESP_SR|buddy_sr|bsr_|srmodels|esp_sr_16|g_voice_listening|handleVoice|srOk")
    hits = []
    for p in sorted(FW_DIR.rglob("*")):
        if p.is_file() and p.name != "web_bundle.h":
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if pat.search(line):
                    hits.append(f"{p.name}:{i}: {line.strip()}")
    assert not (FW_DIR / "buddy_sr.c").exists() and not (FW_DIR / "buddy_sr.h").exists()
    assert hits == [], hits
    parts = [l.split(",") for l in (FW_DIR / "partitions.csv").read_text().splitlines() if l.strip() and not l.startswith("#")]
    rows = [tuple(c.strip() for c in r[:5]) for r in parts]
    assert rows == [
        ("nvs", "data", "nvs", "0x9000", "0x5000"),
        ("otadata", "data", "ota", "0xe000", "0x2000"),
        ("app0", "app", "ota_0", "0x10000", "0x300000"),
        ("app1", "app", "ota_1", "0x310000", "0x300000"),
        ("spiffs", "data", "spiffs", "0x610000", "0x9E0000"),
        ("coredump", "data", "coredump", "0xFF0000", "0x10000"),
    ], rows
    # speaker chirp kept for /api/react
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    assert "static void chirpLoop(void *)" in ino and 'xTaskCreatePinnedToCore(chirpLoop, "chirp"' in ino
    assert "if (chirpTask) xTaskNotifyGive(chirpTask);" in ino


# ---------------- Theme A Luminous Jelly eyes & Eyes-Only LCD (PR #15) ----------------
def test_luminous_jelly_eyes_and_eyes_only_lcd():
    """PR #15: Option 1 Luminous Jelly Theme A RGB565 palette, 2-step halo, glint, widened cheek cut,
    +8 px dirty-box margin, and Eyes-Only LCD mode in buddy_workout.ino."""
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    jelly = (FW_DIR / "jelly_core.h").read_text(encoding="utf-8")

    for define in (
        "#define BG_R        8", "#define BG_G        12", "#define BG_B        32",
        "#define EYE_R       54", "#define EYE_G       242", "#define EYE_B       228",
        "#define EYE_HI_R    168", "#define EYE_HI_G    255", "#define EYE_HI_B    248",
        "#define EYE_GLOW_R  18", "#define EYE_GLOW_G  72", "#define EYE_GLOW_B  88",
        "#define EYE_DIM_R   20", "#define EYE_DIM_G   94", "#define EYE_DIM_B   106",
    ):
        assert define in ino, f"Missing {define}"

    assert "const bool     EYES_ONLY_LCD       = true;" in ino
    drain = _func_body(ino, "static void hudDrainEvents(")
    upd = _func_body(ino, "static bool hudUpdate(")
    assert "if (!EYES_ONLY_LCD) hudApplyEvent(" in drain
    assert "if (EYES_ONLY_LCD) return false;" in upd
    assert "tft.fillScreen(C_BG);" in ino

    draw = _func_body(jelly, "static void drawBlob(")
    assert "1.12f" in draw and "C_EYE_GLOW" in draw
    assert "1.05f" in draw and "C_EYE_DIM" in draw
    assert "C_EYE_HI" in draw and "1.29f" in draw
    assert draw.index("C_EYE_GLOW") < draw.index("C_EYE_DIM") < draw.index("C_EYE)") < draw.index("C_EYE_HI") < draw.index("p.cheek > 0")
    render = _func_body(jelly, "static void renderBlobs(")
    assert "gBox.x0 > 8 ? gBox.x0 - 8 : 0" in render and "gBox.x1 + 8 < SCR_W" in render


def test_pr16_parked_nits_and_targeted_assertions():
    """PR #14/15 nits + Hale's 3 targeted assertions (halo x-scale, glint blink-gate, prefers-reduced-motion)."""
    ino = (FW_DIR / "buddy_workout.ino").read_text(encoding="utf-8")
    jelly = (FW_DIR / "jelly_core.h").read_text(encoding="utf-8")
    readme = (FW_DIR / "README.md").read_text(encoding="utf-8")
    web_src = REPO_ROOT / "workout" / "web" / "src"

    # PR #14 N1: README note on PartitionScheme=custom reporting % against 16 MB
    assert "PartitionScheme=custom" in readme and "16 MB" in readme

    # PR #14 N3: dead voice_listening removed from ota.js
    assert "voice_listening" not in (web_src / "ota.js").read_text(encoding="utf-8")

    # PR #14 N4: unused MIC_SD removed from buddy_workout.ino
    assert "MIC_SD" not in ino
    assert "i2s.setPins(I2S_BCLK, I2S_WS, AMP_DIN);" in ino

    # PR #15 N5: PIN/IP overlay and OTA progress screens use navy C_BG instead of ST77XX_BLACK
    assert "ST77XX_BLACK" not in ino
    info_fn = _func_body(ino, "static void drawInfoOverlay(")
    ota_fn = _func_body(ino, "static bool otaLcdTick(")
    assert "tft.fillScreen(C_BG);" in info_fn
    assert "tft.fillScreen(C_BG);" in ota_fn and "tft.fillRect(100, 140, 120, 30, C_BG);" in ota_fn

    # PR #15 N7: dead bdCard() and api.hq/hb removed
    assert "bdCard" not in (web_src / "app3.js").read_text(encoding="utf-8")
    app1 = (web_src / "app1.js").read_text(encoding="utf-8")
    assert "hq:[]" not in app1 and "hb:false" not in app1

    # PR #15 N4 (Hale's 3 targeted assertions):
    draw = _func_body(jelly, "static void drawBlob(")
    # 1. Halo x-scale (both 1.12f and 1.05f applied to halo[i].x)
    assert "halo[i].x = cx + (pts[i].x - cx) * 1.12f;" in draw
    assert "halo[i].x = cx + (pts[i].x - cx) * 1.05f;" in draw
    # 2. Glint blink-gate
    assert "if (blink > 0.35f && h > 18.0f)" in draw
    # 3. prefers-reduced-motion in CSS
    css = (web_src / "style.css").read_text(encoding="utf-8")
    assert "@media(prefers-reduced-motion:reduce)" in css
