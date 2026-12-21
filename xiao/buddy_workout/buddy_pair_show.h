#pragma once
// Auto pairing PIN (Cody, 21 Dec 2026: "can i get the buddy to detect a pair attempt and show a code?").
// An unpaired browser on the "Pair with your Buddy" screen calls GET /api/ping?pair=1 (open route, reused so the
// route count stays 24). That only asks the LCD to show the PIN overlay; the PIN is never sent back.
// Pure timing logic (no Arduino deps) so it can be unit tested on the host.
//
// Timings:
//   PAIR_SHOW_MS      60 s  one accepted request shows the PIN for 60 s (was 15 s for the button hold).
//   keep-alive              while the pairing screen stays open the browser repeats the request every 20 s,
//                           which keeps the PIN up (each accepted request sets "until = now + 60 s").
//   PAIR_CAP_MS      180 s  the PIN is never kept up longer than 180 s from the first show of a burst.
//   PAIR_REST_MS      60 s  after a burst ends (timeout or cap) requests are ignored for 60 s, so the eyes return.
// Worst case under abuse: 180 s shown, 60 s eyes, repeated (75 % of the time at most).
#include <stdint.h>

static const uint32_t PAIR_SHOW_MS = 60000u;
static const uint32_t PAIR_CAP_MS = 180000u;
static const uint32_t PAIR_REST_MS = 60000u;

struct PairShow {
  uint8_t state;        // 0 idle, 1 showing, 2 rest (requests ignored)
  uint32_t start;       // first show of the current burst
  uint32_t until;       // overlay end
  uint32_t restUntil;
};

// Request from a pairing screen. Returns true when the overlay must be (re)drawn/extended.
static inline bool pairShowRequest(PairShow &s, uint32_t now) {
  if (s.state == 2) {
    if ((int32_t)(now - s.restUntil) < 0) return false;
    s.state = 0;
  }
  if (s.state == 1 && (int32_t)(now - s.until) >= 0) {   // ran out before this request arrived
    s.state = 2; s.restUntil = s.until + PAIR_REST_MS;
    if ((int32_t)(now - s.restUntil) < 0) return false;
    s.state = 0;
  }
  if (s.state == 0) { s.state = 1; s.start = now; s.until = now + PAIR_SHOW_MS; return true; }
  uint32_t want = now + PAIR_SHOW_MS, cap = s.start + PAIR_CAP_MS;
  if ((int32_t)(want - cap) > 0) want = cap;
  if ((int32_t)(want - s.until) > 0) s.until = want;   // keep-alive extends, never shortens
  return true;
}

// Call regularly. Returns true once, when the automatic overlay has just ended (then the eyes come back).
static inline bool pairShowTick(PairShow &s, uint32_t now) {
  if (s.state == 1 && (int32_t)(now - s.until) >= 0) { s.state = 2; s.restUntil = s.until + PAIR_REST_MS; return true; }
  if (s.state == 2 && (int32_t)(now - s.restUntil) >= 0) s.state = 0;
  return false;
}

// The device paired: clear the overlay. No rest afterwards, so the next new device can pair right away.
static inline bool pairShowPaired(PairShow &s) {
  bool was = s.state == 1;
  if (was) s.state = 0;
  return was;
}
