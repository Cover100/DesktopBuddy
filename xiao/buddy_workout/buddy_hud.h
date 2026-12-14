#pragma once
// Slice 4 (architecture §13 Phase 2, Wren hud-design.md): pure, hardware-free logic for the LCD HUD,
// cheers and training nudge. Plain C that also compiles as C++ (included by buddy_web.h and the .ino)
// and is built on the host by tests/host/hud_logic_test.c, so parsing and timing are unit-tested.
// Nothing in here touches tft, the frame buffer, FreeRTOS or Arduino APIs.
#include <stdint.h>
#include <string.h>

// ---- POST /api/buddy events (queued by the HTTP handler, drained by loop()) ----
enum {
  HUD_EV_NONE = 0,
  HUD_EV_REST_START = 1,     // {"event":"rest_start","s":90,"next":"Pull-up"}
  HUD_EV_REST_END = 2,       // skip / cancel: leave the overlay at once (no GO!)
  HUD_EV_SET_DONE = 3,       // 1.0 s squint + one hop
  HUD_EV_PR = 4,             // 2.0 s big hop + stars + "NEW PR!"
  HUD_EV_WORKOUT_START = 5,  // no more nudges today
  HUD_EV_NUDGE_DISMISS = 6,  // no more nudges today
};
#define HUD_QUEUE_LEN 8          // bounded FreeRTOS queue depth (spec §5)
#define HUD_BODY_MAX 160         // max accepted POST /api/buddy event body (bytes)
#define HUD_PUT_MAX 512          // max accepted PUT /api/buddy settings body (day_names)
#define HUD_REST_MAX_S 900       // 15 min upper bound for a rest countdown
#define HUD_NEXT_MAX 24          // "Next: <name>" max chars (spec §2)

typedef struct { uint8_t type; uint16_t seconds; char next[HUD_NEXT_MAX + 1]; uint8_t sw; } HudEvent;   // sw: 0 = rest, 1 = switch to LEFT, 2 = switch to RIGHT (next starts with "Switch to "), 3 = get-into-position lead-in (next starts with "GET READY"), 4/5 = per-rep hold run (next starts with "HOLD": 4 = Right / no side, 5 = Left)

// N-R2: when the queue is full, rest events must not be lost. They go to a single "latest rest"
// slot instead (a later rest_start/rest_end replaces an earlier one, which is the state that matters);
// cheers and nudge events are simply dropped (a late cheer is useless).
static inline int hudRestOverflow(uint8_t type) { return type == HUD_EV_REST_START || type == HUD_EV_REST_END; }
static inline void hudRestSlotStore(HudEvent *slot, uint8_t *has, const HudEvent *ev) { *slot = *ev; *has = 1; }
static inline int hudRestSlotTake(HudEvent *slot, uint8_t *has, HudEvent *out) {
  if (!*has) return 0;
  *out = *slot; *has = 0; return 1;
}

// N-R4: fit "Next: <name>" in maxPx at text size 2 (the smallest readable step, Wren). A size-2 glyph
// cell is 12 px (last one 10). Returns how many name chars to print; *ell = 1 when an ellipsis cell follows.
#define HUD_NEXT_MAX_PX 312
static inline int hudFitNext(const char *name, int maxPx, int *ell) {
  int n = (int)strlen(name), avail = (maxPx + 2) / 12 - 6;   // 6 cells for "Next: "
  *ell = 0;
  if (n <= avail) return n;
  *ell = 1;
  return avail > 1 ? avail - 1 : 0;
}

static inline const char *hudSkipWs(const char *p) {
  while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
  return p;
}

// Pointer just past "<key>"<ws>:<ws>, or NULL. key includes its quotes, e.g. "\"event\"".
static inline const char *hudFindValue(const char *body, const char *key) {
  const char *p = strstr(body, key);
  if (!p) return NULL;
  p = hudSkipWs(p + strlen(key));
  if (*p != ':') return NULL;
  return hudSkipWs(p + 1);
}

// Switch-sides payload in "next": "Switch to L" or "Switch to R", optionally followed by " - <exercise>".
// Returns 1 (to LEFT) or 2 (to RIGHT), 0 when it is not a switch. The "Switch to " prefix and side are removed,
// so next keeps only the exercise name. Legacy "Switch to LEFT"/"Switch to RIGHT" (no exercise) give an empty name.
// The 5 s "Get into position" lead-in reuses the same hook: "GET READY" or "GET READY - <exercise>" returns 3.
// Fallback cut of an LCD label longer than n chars (designer review, 14 Dec 2026): cut at a word boundary and strip trailing
// spaces / punctuation, never add a ".". A single word longer than n is cut hard.
static inline void hudWordCut(char *s, size_t n) {
  size_t len = strlen(s);
  if (len <= n) return;
  size_t k = n;
  if (s[n] != ' ') { size_t j = n; while (j > 0 && s[j] != ' ') j--; if (j > 0) k = j; }
  s[k] = 0;
  while (k > 0 && strchr(" .,;:!?/-", s[k - 1])) s[--k] = 0;
}

// Per-rep hold run (stretch timings): "HOLD - <label>", "HOLD R - <label>" or "HOLD L - <label>". Returns 4 (Right / no side:
// Sky Blue HOLD header) or 5 (Left: amber HOLD header), 0 when it is not a hold. The prefix is removed, the label stays.
static inline uint8_t hudHoldSide(char *next) {
  if (strncmp(next, "HOLD", 4) != 0) return 0;
  const char *q = next + 4;
  uint8_t sw = 4;
  if ((q[0] == ' ' && (q[1] == 'R' || q[1] == 'L') && strncmp(q + 2, " - ", 3) == 0)) { sw = q[1] == 'L' ? 5 : 4; q += 5; }
  else if (strncmp(q, " - ", 3) == 0) q += 3;
  else return 0;
  memmove(next, q, strlen(q) + 1);
  return sw;
}

static inline uint8_t hudSwitchSide(char *next) {
  if (strncmp(next, "HOLD", 4) == 0) { uint8_t h = hudHoldSide(next); if (h) return h; }
  if (strncmp(next, "GET READY", 9) == 0 && (next[9] == 0 || strncmp(next + 9, " - ", 3) == 0)) {
    const char *q = next + (next[9] ? 12 : 9);
    memmove(next, q, strlen(q) + 1);
    return 3;
  }
  if (strncmp(next, "Switch to ", 10) != 0) return 0;
  const char *p = next + 10;
  uint8_t sw;
  if ((p[0] == 'L' || p[0] == 'R') && (p[1] == 0 || (p[1] == ' ' && p[2] == '-' && p[3] == ' '))) { sw = p[0] == 'R' ? 2 : 1; p += p[1] ? 4 : 1; }
  else if (strncmp(p, "LEFT", 4) == 0 && p[4] == 0) { sw = 1; p += 4; }
  else if (strncmp(p, "RIGHT", 5) == 0 && p[5] == 0) { sw = 2; p += 5; }
  else return 0;
  memmove(next, p, strlen(p) + 1);
  return sw;
}

// Copy a JSON string value (p points at the opening quote) as printable ASCII for the 6x8 GFX font.
// Escapes are reduced to their character, non-ASCII bytes become '?'. Names longer than max are
// cut to max-1 chars + "." (spec §2). Returns 0 if the string is not terminated.
static inline int hudCopyText(const char *p, char *out, size_t max) {
  if (*p != '"') return 0;
  p++;
  size_t n = 0;
  int cut = 0;
  while (*p && *p != '"') {
    char c = *p++;
    if (c == '\\') { if (!*p) return 0; c = *p++; if (c == 'u') { for (int i = 0; i < 4 && *p; i++) p++; c = '?'; } }
    if ((unsigned char)c < 32 || (unsigned char)c > 126) c = '?';   // ASCII-only font: anything else is drawn as '?'
    if (n < max) out[n++] = c; else cut = 1;
  }
  if (*p != '"') return 0;
  if (cut) { n = max - 1; out[n++] = '.'; }
  out[n] = '\0';
  return 1;
}

// Strict unsigned integer at p (1..4 digits, no fraction/exponent). Returns -1 when invalid.
static inline int32_t hudParseUint(const char *p) {
  if (!p || *p < '0' || *p > '9') return -1;
  int32_t v = 0;
  int digits = 0;
  while (*p >= '0' && *p <= '9') { if (++digits > 4) return -1; v = v * 10 + (*p - '0'); p++; }
  if (*p == '.' || *p == 'e' || *p == 'E') return -1;
  return v;
}

// Parse a /api/buddy event without a JSON library. Returns 1 and fills *out, or 0 (handler -> 400).
static inline int hudParseEvent(const char *body, HudEvent *out) {
  if (!body || !out) return 0;
  const char *p = hudFindValue(body, "\"event\"");
  char name[16];
  if (!p || !hudCopyText(p, name, sizeof(name) - 1)) return 0;
  size_t nl = strlen(name);
  if (nl == 0) return 0;                                           // {"event":""} (Hale S1)
  if (nl == sizeof(name) - 1 && name[nl - 1] == '.') return 0;     // too long
  memset(out, 0, sizeof(*out));
  if (strcmp(name, "rest_end") == 0) out->type = HUD_EV_REST_END;
  else if (strcmp(name, "set_done") == 0) out->type = HUD_EV_SET_DONE;
  else if (strcmp(name, "pr") == 0) out->type = HUD_EV_PR;
  else if (strcmp(name, "workout_start") == 0) out->type = HUD_EV_WORKOUT_START;
  else if (strcmp(name, "nudge_dismiss") == 0) out->type = HUD_EV_NUDGE_DISMISS;
  else if (strcmp(name, "rest_start") == 0) {
    int32_t s = hudParseUint(hudFindValue(body, "\"s\""));
    if (s < 1 || s > HUD_REST_MAX_S) return 0;
    out->type = HUD_EV_REST_START;
    out->seconds = (uint16_t)s;
    const char *nx = hudFindValue(body, "\"next\"");
    char raw[HUD_NEXT_MAX + 104];   // 128 B: a long name keeps its " - R"/" - L" suffix until the cut below
    raw[0] = 0;   // room for the "Switch to L · " prefix (14 chars), or "GET READY - " + a long name + " - R", in front of / around a full name
    if (nx && !hudCopyText(nx, raw, sizeof(raw) - 1)) return 0;
    out->sw = nx ? hudSwitchSide(raw) : 0;
    if (strlen(raw) > HUD_NEXT_MAX) {
      size_t rl = strlen(raw);
      int sided = rl >= 4 && raw[rl - 4] == ' ' && raw[rl - 3] == '-' && raw[rl - 2] == ' ' && (raw[rl - 1] == 'R' || raw[rl - 1] == 'L');
      if ((out->sw == 3 || out->sw == 0 || out->sw >= 4) && sided) {
        // a " - R"/" - L" suffix always shows: the name is cut at a word boundary first, then the suffix
        char suf[5];
        memcpy(suf, raw + rl - 4, 5);
        raw[rl - 4] = 0;
        hudWordCut(raw, HUD_NEXT_MAX - 4);
        strcat(raw, suf);
      } else hudWordCut(raw, HUD_NEXT_MAX);   // names longer than 24: cut at a word boundary, no trailing "."
    }
    memcpy(out->next, raw, strlen(raw) + 1);   // per-side pages: the 10 s switch step reuses rest_start
  } else {
    return 0;
  }
  return 1;
}

// ---- Settings (GET/PUT /api/buddy, stored in NVS) ----
#define HUD_NAME_MAX 16          // day_names entries, chars each (Wren decision 1)

// Pointer just past the closing quote of the JSON string at p (p at the opening quote), or NULL.
static inline const char *hudStrEnd(const char *p) {
  if (*p != '"') return NULL;
  for (p++; *p; p++) {
    if (*p == '\\') { if (!*++p) return NULL; }
    else if (*p == '"') return p + 1;
  }
  return NULL;
}

// "day_names":["Upper A",...] with exactly 7 strings (Mon..Sun), each <= 16 printable chars.
// Returns 1 parsed into out, 0 invalid, -1 absent. '"', '\' and '|' (NVS separator) become a single quote.
static inline int hudParseDayNames(const char *body, char out[7][HUD_NAME_MAX + 1]) {
  const char *p = hudFindValue(body, "\"day_names\"");
  if (!p) return -1;
  if (*p != '[') return 0;
  p = hudSkipWs(p + 1);
  char tmp[7][HUD_NAME_MAX + 1];
  for (int i = 0; i < 7; i++) {
    char one[HUD_NAME_MAX + 2];
    if (*p != '"' || !hudCopyText(p, one, HUD_NAME_MAX + 1) || strlen(one) > HUD_NAME_MAX) return 0;
    for (char *c = one; *c; c++) if (*c == '\"' || *c == '\\' || *c == '|') *c = '\'';
    memcpy(tmp[i], one, strlen(one) + 1);
    p = hudSkipWs(hudStrEnd(p));
    if (i < 6) { if (*p != ',') return 0; p = hudSkipWs(p + 1); }
  }
  if (*p != ']') return 0;
  memcpy(out, tmp, sizeof(tmp));
  return 1;
}
typedef struct {
  uint8_t rest, cheer, nudge;  // feature toggles, default on
  int32_t quiet_ymd;           // "Skip today": YYYYMMDD it applies to (clears itself at midnight)
  uint8_t days;                // training-day mask from the plan, bit 0 = Sunday ... bit 6 = Saturday
  char names[7][HUD_NAME_MAX + 1];   // session short names Mon..Sun from the SPA ("" = use weekday)
} HudSettings;

// Read an optional JSON boolean. Returns 1/0 when present and valid, -1 when absent, -2 when invalid.
static inline int hudParseBool(const char *body, const char *key) {
  const char *p = hudFindValue(body, key);
  if (!p) return -1;
  if (strncmp(p, "true", 4) == 0) return 1;
  if (strncmp(p, "false", 5) == 0) return 0;
  return -2;
}

// Apply a PUT body (any subset of rest/cheer/nudge/quiet_today/days) to *s. todayYmd is the local date
// (0 when the clock is not synced: quiet_today:true then cannot be dated and is rejected).
// Returns 1 on success, 0 on invalid input (nothing applied).
static inline int hudApplySettings(const char *body, HudSettings *s, int32_t todayYmd) {
  if (!body || !s) return 0;
  int r = hudParseBool(body, "\"rest\""), c = hudParseBool(body, "\"cheer\""),
      n = hudParseBool(body, "\"nudge\""), q = hudParseBool(body, "\"quiet_today\"");
  if (r == -2 || c == -2 || n == -2 || q == -2) return 0;
  int32_t days = -1;
  if (hudFindValue(body, "\"days\"")) {
    days = hudParseUint(hudFindValue(body, "\"days\""));
    if (days < 0 || days > 127) return 0;
  }
  if (q == 1 && todayYmd <= 0) return 0;
  char names[7][HUD_NAME_MAX + 1];
  int dn = hudParseDayNames(body, names);
  if (dn == 0) return 0;
  if (r == -1 && c == -1 && n == -1 && q == -1 && days < 0 && dn < 0) return 0;   // nothing recognised
  if (dn == 1) memcpy(s->names, names, sizeof(names));
  if (r >= 0) s->rest = (uint8_t)r;
  if (c >= 0) s->cheer = (uint8_t)c;
  if (n >= 0) s->nudge = (uint8_t)n;
  if (q == 1) s->quiet_ymd = todayYmd;
  if (q == 0) s->quiet_ymd = 0;
  if (days >= 0) s->days = (uint8_t)days;
  return 1;
}

// ---- Local time (Australia/Brisbane = UTC+10 all year, no DST) ----
#define HUD_TZ_OFFSET_S (10L * 3600L)
#define HUD_WIN_START_MIN (16 * 60)   // 16:00 window opens
#define HUD_WIN_END_MIN   (19 * 60)   // 19:00 window closes, never nudge at/after
#define HUD_NUDGE_EVERY_MIN 45        // 16:00, 16:45, 17:30, 18:15
#define HUD_NUDGE_SLOTS 4
#define HUD_NUDGE_SHOW_MS 60000u      // each show lasts 60 s
#define HUD_SNOOZE_MS (45u * 60000u)  // button short press while showing

typedef struct { int32_t ymd; int minutes; int wday; } HudLocal;   // wday 0 = Sunday

static inline int32_t hudYmdFromDays(int64_t z) {   // Howard Hinnant's civil-from-days
  z += 719468;
  int64_t era = (z >= 0 ? z : z - 146096) / 146097;
  int64_t doe = z - era * 146097;
  int64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  int64_t y = yoe + era * 400;
  int64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  int64_t mp = (5 * doy + 2) / 153;
  int64_t d = doy - (153 * mp + 2) / 5 + 1;
  int64_t m = mp < 10 ? mp + 3 : mp - 9;
  if (m <= 2) y++;
  return (int32_t)(y * 10000 + m * 100 + d);
}

// Independent of the libc TZ, so it is right whether time came from NTP or the phone (/api/time).
static inline HudLocal hudLocalFromEpoch(int64_t epochS) {
  int64_t t = epochS + HUD_TZ_OFFSET_S;
  int64_t days = t >= 0 ? t / 86400 : -((-t + 86399) / 86400);
  int64_t sod = t - days * 86400;
  HudLocal r;
  r.ymd = hudYmdFromDays(days);
  r.minutes = (int)(sod / 60);
  r.wday = (int)(((days % 7) + 7 + 4) % 7);   // 1970-01-01 was a Thursday
  return r;
}

// Nudge slot for a local time: 0..3 inside [16:00,19:00), else -1.
static inline int hudNudgeSlot(int minutes) {
  if (minutes < HUD_WIN_START_MIN || minutes >= HUD_WIN_END_MIN) return -1;
  int k = (minutes - HUD_WIN_START_MIN) / HUD_NUDGE_EVERY_MIN;
  return k < HUD_NUDGE_SLOTS ? k : HUD_NUDGE_SLOTS - 1;
}

typedef struct {
  int enabled, timeOk;
  int minutes, wday;
  int32_t todayYmd;
  uint8_t days;              // training-day mask
  int32_t quietYmd;          // "Skip today" date
  int32_t lastWorkoutYmd;    // last strength/cardio/baseline session logged
  int32_t suppressYmd;       // workout_start / nudge_dismiss date
  uint8_t shownMask;         // slots already shown today (bit k)
  int32_t shownYmd;          // date shownMask belongs to
  int snoozed;               // 1 while a button snooze is running
  int idle;                  // screen idle (no PIN overlay, voice, rest, cheer)
} HudNudgeIn;

// The single nudge decision (spec §4): returns the slot index to show now, or -1.
// Each slot (16:00/16:45/17:30/18:15) shows at most once; a slot missed because the screen was busy
// is not re-shown later than its own 45-min period. Never outside the window.
static inline int hudNudgeDue(const HudNudgeIn *in) {
  if (!in->enabled || !in->timeOk || in->todayYmd <= 0 || !in->idle || in->snoozed) return -1;
  if (!((in->days >> (in->wday & 7)) & 1)) return -1;
  if (in->quietYmd == in->todayYmd || in->suppressYmd == in->todayYmd) return -1;
  if (in->lastWorkoutYmd == in->todayYmd) return -1;
  int k = hudNudgeSlot(in->minutes);
  if (k < 0) return -1;
  uint8_t mask = in->shownYmd == in->todayYmd ? in->shownMask : 0;
  if ((mask >> k) & 1) return -1;
  return k;
}

// Hale S3: remember a workout only when it is dated today, so one future-dated line can't silence
// the nudge forever. Returns the new "workout logged on" date.
static inline int32_t hudLoggedTodayUpdate(int32_t cur, int32_t lineYmd, int32_t todayYmd) {
  return (todayYmd > 0 && lineYmd == todayYmd) ? todayYmd : cur;
}

// day_names are Mon..Sun; HudLocal.wday is 0 = Sunday.
static inline int hudDayNameIndex(int wday) { return ((wday % 7) + 6) % 7; }

// For one NDJSON log line: YYYYMMDD of a strength/baseline session or cardio entry, else 0.
static inline int32_t hudWorkoutYmdFromLine(const char *line) {
  if (!line) return 0;
  const char *t = hudFindValue(line, "\"t\"");
  if (!t) return 0;
  if (strncmp(t, "\"session\"", 9) != 0 && strncmp(t, "\"cardio\"", 8) != 0) return 0;
  const char *del = hudFindValue(line, "\"deleted\"");
  if (del && strncmp(del, "true", 4) == 0) return 0;
  const char *d = hudFindValue(line, "\"date\"");
  if (!d || *d != '"') return 0;
  d++;
  for (int i = 0; i < 10; i++) {
    if (i == 4 || i == 7) { if (d[i] != '-') return 0; }
    else if (d[i] < '0' || d[i] > '9') return 0;
  }
  if (d[10] != '"') return 0;
  int32_t y = (d[0] - '0') * 1000 + (d[1] - '0') * 100 + (d[2] - '0') * 10 + (d[3] - '0');
  int32_t m = (d[5] - '0') * 10 + (d[6] - '0');
  int32_t dd = (d[8] - '0') * 10 + (d[9] - '0');
  if (m < 1 || m > 12 || dd < 1 || dd > 31) return 0;
  return y * 10000 + m * 100 + dd;
}

// ---- Rest countdown + cheer timing ----
#define HUD_GO_MS 1500u
static inline uint32_t hudRestSecondsLeft(uint32_t nowMs, uint32_t restEndMs) {   // ceil, like the phone
  int32_t left = (int32_t)(restEndMs - nowMs);
  if (left <= 0) return 0;
  return ((uint32_t)left + 999u) / 1000u;
}

// Rest bar fill width (track 272 px, min 10 px while time is left).
static inline int hudRestBarW(uint32_t leftMs, uint32_t totalMs) {
  if (totalMs == 0 || leftMs == 0) return 0;
  uint32_t w = (uint32_t)(((uint64_t)leftMs * 272u) / totalMs);
  if (w > 272u) w = 272u;
  return w < 10u ? 10 : (int)w;
}

// Digit cell x positions (84 px tabular cells centred on x=160). Returns the digit count (1..3).
static inline int hudDigitCells(uint32_t secs, int xs[3], int digits[3]) {
  int n = secs >= 100 ? 3 : (secs >= 10 ? 2 : 1);
  int x0 = 160 - n * 42;
  for (int i = 0; i < n; i++) xs[i] = x0 + i * 84;
  if (n == 3) { digits[0] = (int)(secs / 100) % 10; digits[1] = (int)(secs / 10) % 10; digits[2] = (int)secs % 10; }
  else if (n == 2) { digits[0] = (int)(secs / 10); digits[1] = (int)(secs % 10); }
  else digits[0] = (int)secs;
  return n;
}

// 7-segment masks (bit 0=a top, 1=b top-right, 2=c bottom-right, 3=d bottom, 4=e bottom-left,
// 5=f top-left, 6=g middle) for 0-9.
static const uint8_t HUD_SEG[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};

#define HUD_CHEER_SET_MS 1000u
#define HUD_CHEER_PR_MS 2000u
static inline float hudSinHop(uint32_t t, uint32_t a, uint32_t b, float px) {
  if (t < a || t >= b) return 0.0f;
  float u = (float)(t - a) / (float)(b - a);
  // sin(pi*u) via a parabola-free polynomial would be fine, but sinf is cheap enough on the S3.
  float s = u * (1.0f - u) * 4.0f;   // smooth 0..1..0 hump (sine-like ease, no libm needed)
  return -px * s;
}
// PR before a rest (Wren decision 4): the phone sends "pr" then "rest_start". The rest clock starts when
// rest_start is received (restEnd = receipt + s), but the overlay waits while the 2 s PR cheer plays, so
// it then appears with the remaining time (no drift). A set-done cheer never delays the overlay.
static inline int hudRestOverlayDeferred(int restActive, int restGo, int cheerKind) {
  return restActive && !restGo && cheerKind == 2;
}

// Set-done squint (Wren decision 6): rows flattened off the top of each eye during the hop.
static inline int hudSquintRows(int isPr, uint32_t t, int eyeH) {
  if (isPr || t < 150 || t >= 800 || eyeH <= 0) return 0;
  return eyeH * 22 / 100;
}

// Vertical offset (px, negative = up) of both eyes during a cheer (spec §3), both eyes in sync.
static inline float hudCheerOffset(int isPr, uint32_t t) {
  if (isPr) return hudSinHop(t, 150, 550, 28.0f) + hudSinHop(t, 900, 1300, 12.0f);
  return hudSinHop(t, 150, 450, 18.0f) + hudSinHop(t, 450, 800, 4.0f);
}
