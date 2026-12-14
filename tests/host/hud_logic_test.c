/* Host unit test for xiao/buddy_workout/buddy_hud.h (Slice 4 pure HUD logic).
 * Built and run by tests/test_firmware_checks.py with: gcc -std=c99 -Wall -Wextra -Werror */
#include <stdio.h>
#include "../../xiao/buddy_workout/buddy_hud.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

static int64_t epochFor(int y, int mo, int d, int hh, int mm) {   /* Brisbane local -> UTC epoch */
  /* days from civil (inverse of hudYmdFromDays) */
  int64_t yy = y - (mo <= 2);
  int64_t era = (yy >= 0 ? yy : yy - 399) / 400;
  int64_t yoe = yy - era * 400;
  int64_t doy = (153 * (mo + (mo > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  int64_t doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  int64_t days = era * 146097 + doe - 719468;
  return days * 86400 + hh * 3600 + mm * 60 - HUD_TZ_OFFSET_S;
}

static HudNudgeIn base(int minutes) {
  HudNudgeIn in;
  memset(&in, 0, sizeof(in));
  in.enabled = 1; in.timeOk = 1; in.minutes = minutes; in.wday = 1; in.todayYmd = 20261214;
  in.days = 0x7F; in.idle = 1;
  return in;
}

int main(void) {
  HudEvent ev;
  /* --- event parsing --- */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"Pull-up\"}", &ev) && ev.type == HUD_EV_REST_START && ev.seconds == 90 && strcmp(ev.next, "Pull-up") == 0);
  CHECK(hudParseEvent("{ \"event\" : \"rest_start\" , \"s\" : 1 }", &ev) && ev.seconds == 1 && ev.next[0] == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":900}", &ev) && ev.seconds == 900);
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":901}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":0}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":-5}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":9.5}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":\"90\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"unterminated}", &ev));
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Chest-supported DB row long name\"}", &ev) && strcmp(ev.next, "Chest-supported DB row") == 0);   /* fallback cut: word boundary, no trailing "." */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Caf\\u00e9 \\\"x\\\"\"}", &ev) && strcmp(ev.next, "Caf? \"x\"") == 0);
  /* Side pages: "Switch to L|R - <exercise>" marks the switch step; sw 1 = to LEFT, 2 = to RIGHT, and next keeps only the exercise.
     Legacy "Switch to LEFT"/"Switch to RIGHT" still mark a switch (empty name). A normal exercise name is not a switch. */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to L - One-arm DB row\"}", &ev) && ev.seconds == 10 && ev.sw == 1 && strcmp(ev.next, "One-arm DB row") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":15,\"next\":\"Switch to R - One-arm DB row\"}", &ev) && ev.sw == 2 && strcmp(ev.next, "One-arm DB row") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to L - Bulgarian split squat\"}", &ev) && ev.sw == 1 && strcmp(ev.next, "Bulgarian split squat") == 0);   /* 21-char name fits after the prefix */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to L - Kneeling hip flexor stretch\"}", &ev) && ev.sw == 1 && strcmp(ev.next, "Kneeling hip flexor") == 0);   /* fallback cut: word boundary, no trailing "." */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to LEFT\"}", &ev) && ev.sw == 1 && ev.next[0] == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to RIGHT\"}", &ev) && ev.sw == 2 && ev.next[0] == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":10,\"next\":\"Switch to the bench\"}", &ev) && ev.sw == 0);
  /* Get-into-position lead-in: "GET READY - <exercise>" is sw 3 (same amber treatment), next keeps only the exercise; bare "GET READY" gives an empty name;
     a name that merely starts with those words, or a normal rest footer, is not a lead-in. */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - Plank\"}", &ev) && ev.seconds == 5 && ev.sw == 3 && strcmp(ev.next, "Plank") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":7,\"next\":\"GET READY - Kneeling hip flexor stretch\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "Kneeling hip flexor") == 0);   /* fallback cut: word boundary, no trailing "." */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY\"}", &ev) && ev.sw == 3 && ev.next[0] == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READYING\"}", &ev) && ev.sw == 0 && strcmp(ev.next, "GET READYING") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Plank\"}", &ev) && ev.sw == 0);
  /* Per-side lead-in: the footer ends in " - R"/" - L"; a long name is cut but the suffix survives the 24-char cut. A short one is kept as is. */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - Kneeling hip flexor stretch - R\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "Kneeling hip flexor - R") == 0);   /* suffix kept, name cut at a word boundary */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - A very long stretch name indeed - L\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "A very long stretch - L") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - Calf stretch - L\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "Calf stretch - L") == 0);
  /* exactly 24 chars stays whole */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - Kneeling hip flexor. - R\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "Kneeling hip flexor. - R") == 0);
  /* a very long name: the copy buffer keeps the suffix, and the cut keeps it too */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":5,\"next\":\"GET READY - An extremely long stretch name that goes on and on - L\"}", &ev) && ev.sw == 3 && strcmp(ev.next, "An extremely long - L") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"One-arm DB row - R\"}", &ev) && ev.sw == 0 && strcmp(ev.next, "One-arm DB row - R") == 0);   /* rest after Left */
  /* Per-rep hold run: "HOLD - <label>" / "HOLD R - <label>" / "HOLD L - <label>" -> sw 4 (Right / no side) / 5 (Left); prefix removed.
     "HOLDING..." or a bare "HOLD" is not a hold. */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":30,\"next\":\"HOLD R - WGS x5 - R\"}", &ev) && ev.sw == 4 && strcmp(ev.next, "WGS x5 - R") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":30,\"next\":\"HOLD L - WGS x5 - L\"}", &ev) && ev.sw == 5 && strcmp(ev.next, "WGS x5 - L") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":8,\"next\":\"HOLD - Scap pull-ups x8\"}", &ev) && ev.sw == 4 && strcmp(ev.next, "Scap pull-ups x8") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":8,\"next\":\"HOLD - Hip hinges x8\"}", &ev) && ev.sw == 4 && strcmp(ev.next, "Hip hinges x8") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":8,\"next\":\"HOLDING\"}", &ev) && ev.sw == 0 && strcmp(ev.next, "HOLDING") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":8,\"next\":\"HOLD\"}", &ev) && ev.sw == 0);
  /* fallback cut strips trailing punctuation and never adds "." */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Abcdefghijklmnopqrstuvw. xyz\"}", &ev) && strcmp(ev.next, "Abcdefghijklmnopqrstuvw") == 0);
  /* ASCII-only LCD font: a non-ASCII character (e.g. the old middle dot, raw UTF-8 or \u00b7) is drawn as '?' */
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"One-arm DB row \\u00b7 R\"}", &ev) && strcmp(ev.next, "One-arm DB row ? R") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"Incline DB press 30\\u00b0\"}", &ev) && strcmp(ev.next, "Incline DB press 30?") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90,\"next\":\"Pull-up\"}", &ev) && ev.sw == 0 && strcmp(ev.next, "Pull-up") == 0);
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":90}", &ev) && ev.sw == 0 && ev.next[0] == 0);
  CHECK(hudParseEvent("{\"event\":\"set_done\"}", &ev) && ev.type == HUD_EV_SET_DONE);
  CHECK(hudParseEvent("{\"event\":\"pr\"}", &ev) && ev.type == HUD_EV_PR);
  CHECK(hudParseEvent("{\"event\":\"rest_end\"}", &ev) && ev.type == HUD_EV_REST_END);
  CHECK(hudParseEvent("{\"event\":\"workout_start\"}", &ev) && ev.type == HUD_EV_WORKOUT_START);
  CHECK(hudParseEvent("{\"event\":\"nudge_dismiss\"}", &ev) && ev.type == HUD_EV_NUDGE_DISMISS);
  CHECK(!hudParseEvent("{\"event\":\"explode\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"\"}", &ev));
  /* N-R4: "Next:" fits 312 px at size 2, else 19 chars + an ellipsis cell (26 cells = 310 px) */
  { int ell = 9;
    CHECK(hudFitNext("Parallel bar dip", HUD_NEXT_MAX_PX, &ell) == 16 && ell == 0);
    CHECK(hudFitNext("12345678901234567890", HUD_NEXT_MAX_PX, &ell) == 20 && ell == 0);   /* 26 cells = 310 px */
    CHECK(hudFitNext("Chest-supported DB row", HUD_NEXT_MAX_PX, &ell) == 19 && ell == 1);
    CHECK((6 + 19 + 1) * 12 - 2 <= HUD_NEXT_MAX_PX);
    CHECK(hudFitNext("abcdefghijklmnopqrstuvwx", HUD_NEXT_MAX_PX, &ell) == 19 && ell == 1);   /* HUD_NEXT_MAX */
    CHECK(hudFitNext("", HUD_NEXT_MAX_PX, &ell) == 0 && ell == 0); }
  /* N-R2: queue full -> rest events coalesce into the latest-rest slot, cheers are dropped */
  { HudEvent slot, out, a, b; uint8_t has = 0; memset(&a, 0, sizeof(a)); memset(&b, 0, sizeof(b));
    a.type = HUD_EV_REST_START; a.seconds = 90; b.type = HUD_EV_REST_END;
    CHECK(hudRestOverflow(HUD_EV_REST_START) && hudRestOverflow(HUD_EV_REST_END));
    CHECK(!hudRestOverflow(HUD_EV_SET_DONE) && !hudRestOverflow(HUD_EV_PR) && !hudRestOverflow(HUD_EV_NUDGE_DISMISS));
    CHECK(!hudRestSlotTake(&slot, &has, &out));
    hudRestSlotStore(&slot, &has, &a);
    CHECK(hudRestSlotTake(&slot, &has, &out) && out.type == HUD_EV_REST_START && out.seconds == 90);
    CHECK(!hudRestSlotTake(&slot, &has, &out));                       /* taken once */
    hudRestSlotStore(&slot, &has, &a); hudRestSlotStore(&slot, &has, &b);   /* skip arrives too: latest wins */
    CHECK(hudRestSlotTake(&slot, &has, &out) && out.type == HUD_EV_REST_END); }                 /* Hale S1: empty name, no OOB read */
  CHECK(!hudParseEvent("{\"event\":\"\",\"s\":5}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"workout_started_x\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":42}", &ev));
  CHECK(!hudParseEvent("{}", &ev));
  CHECK(!hudParseEvent("", &ev));
  CHECK(!hudParseEvent(NULL, &ev));

  /* --- settings --- */
  HudSettings s;
  memset(&s, 0, sizeof(s)); s.rest = s.cheer = s.nudge = 1; s.days = 0x7F;
  CHECK(hudApplySettings("{\"rest\":false}", &s, 20261214) && s.rest == 0 && s.cheer == 1);
  CHECK(hudApplySettings("{\"quiet_today\":true,\"days\":62}", &s, 20261214) && s.quiet_ymd == 20261214 && s.days == 62);
  CHECK(hudApplySettings("{\"quiet_today\":false}", &s, 20261214) && s.quiet_ymd == 0);
  CHECK(!hudApplySettings("{\"quiet_today\":true}", &s, 0));          /* no clock: cannot date it */
  CHECK(!hudApplySettings("{\"nudge\":\"yes\"}", &s, 20261214));
  CHECK(!hudApplySettings("{\"days\":128}", &s, 20261214));
  CHECK(!hudApplySettings("{\"other\":1}", &s, 20261214));
  CHECK(s.nudge == 1);


  /* --- day_names (Wren decision 1) --- */
  CHECK(hudApplySettings("{\"day_names\":[\"Upper A\",\"Lower A\",\"Cardio A\",\"Upper Push\",\"Upper Pull\",\"Lower B\",\"Cardio B\"]}", &s, 20261214));
  CHECK(strcmp(s.names[0], "Upper A") == 0 && strcmp(s.names[6], "Cardio B") == 0);
  CHECK(hudApplySettings("{\"days\":127, \"day_names\" : [ \"A|B\" , \"\", \"x\\\"y\", \"1234567890123456\", \"e\", \"f\", \"g\" ] }", &s, 20261214));
  CHECK(strcmp(s.names[0], "A'B") == 0 && s.names[1][0] == 0 && strcmp(s.names[2], "x'y") == 0 && strlen(s.names[3]) == 16);
  CHECK(!hudApplySettings("{\"day_names\":[\"a\",\"b\",\"c\",\"d\",\"e\",\"f\"]}", &s, 20261214));            /* 6 names */
  CHECK(!hudApplySettings("{\"day_names\":[\"a\",\"b\",\"c\",\"d\",\"e\",\"f\",\"g\",\"h\"]}", &s, 20261214));  /* 8 names */
  CHECK(!hudApplySettings("{\"day_names\":[\"12345678901234567\",\"b\",\"c\",\"d\",\"e\",\"f\",\"g\"]}", &s, 20261214)); /* 17 chars */
  CHECK(!hudApplySettings("{\"day_names\":\"Upper A\"}", &s, 20261214));
  CHECK(!hudApplySettings("{\"day_names\":[1,2,3,4,5,6,7]}", &s, 20261214));
  CHECK(strcmp(s.names[0], "A'B") == 0);   /* rejected PUTs change nothing */
  CHECK(hudApplySettings("{\"day_names\":[\"Caf\xc3\xa9\",\"\\\\x\",\"b\",\"c\",\"d\",\"e\",\"f\"]}", &s, 20261214));
  CHECK(strcmp(s.names[0], "Caf??") == 0 && strcmp(s.names[1], "'x") == 0);   /* raw UTF-8 bytes -> '?', backslash -> ' */
  CHECK(!hudApplySettings("{\"day_names\":[\"\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\",\"b\",\"c\",\"d\",\"e\",\"f\",\"g\"]}", &s, 20261214)); /* 18 bytes */
  CHECK(!hudApplySettings("{\"day_names\":[\"a\",\"b\",\"c\",\"d\",\"e\",\"f\",\"g\"}", &s, 20261214));   /* missing ] */
  CHECK(!hudApplySettings("{\"day_names\":[\"a\",\"b\",\"c\",\"d\",\"e\",\"f\",\"unterminated]}", &s, 20261214));
  /* index mapping: Mon..Sun names vs wday 0 = Sunday */
  CHECK(hudDayNameIndex(1) == 0 && hudDayNameIndex(0) == 6 && hudDayNameIndex(6) == 5);
  /* Hale S3: only a line dated today counts; a future-dated line can't silence the nudge */
  CHECK(hudLoggedTodayUpdate(0, 20261214, 20261214) == 20261214);
  CHECK(hudLoggedTodayUpdate(0, 20991231, 20261214) == 0);
  CHECK(hudLoggedTodayUpdate(20261213, 20261201, 20261214) == 20261213);
  CHECK(hudLoggedTodayUpdate(0, 20261214, 0) == 0);   /* clock not synced */
  { HudNudgeIn in2; memset(&in2, 0, sizeof(in2)); in2.enabled = 1; in2.timeOk = 1; in2.minutes = 17 * 60; in2.wday = 1; in2.todayYmd = 20261214; in2.days = 0x7F; in2.idle = 1;
    in2.lastWorkoutYmd = hudLoggedTodayUpdate(0, 20991231, 20261214); CHECK(hudNudgeDue(&in2) == 1); }

  /* --- PR before a rest (Wren decision 4): overlay waits for the PR cheer, clock does not drift --- */
  CHECK(hudRestOverlayDeferred(1, 0, 2) == 1);   /* PR cheer playing: rest waits */
  CHECK(hudRestOverlayDeferred(1, 0, 1) == 0);   /* set-done cheer: countdown straight away */
  CHECK(hudRestOverlayDeferred(1, 0, 0) == 0 && hudRestOverlayDeferred(0, 0, 2) == 0 && hudRestOverlayDeferred(1, 1, 2) == 0);
  { /* pr at t=0, rest_start{90} received at t=40 ms -> restEnd = 90040; cheer ends at 2000 ms */
    uint32_t prAt = 1000, restRx = prAt + 40, restEnd = restRx + 90u * 1000u, cheerEnd = prAt + HUD_CHEER_PR_MS;
    CHECK(hudRestOverlayDeferred(1, 0, 2) && hudRestSecondsLeft(cheerEnd - 1, restEnd) == 89);
    CHECK(hudRestSecondsLeft(cheerEnd, restEnd) == 89);          /* overlay first shows 89, not 90 */
    CHECK(hudRestSecondsLeft(restRx + 30000, restEnd) == 60);    /* same as the phone 30 s into the rest */
    CHECK(hudRestSecondsLeft(restEnd, restEnd) == 0);            /* GO! lands with the phone beep */
    CHECK(hudRestBarW(restEnd - cheerEnd, 90000) < 272);          /* bar already shortened */
  }

  /* --- set-done squint (Wren decision 6) --- */
  CHECK(hudSquintRows(0, 100, 116) == 0 && hudSquintRows(0, 300, 116) == 25 && hudSquintRows(0, 800, 116) == 0);
  CHECK(hudSquintRows(1, 300, 116) == 0);

  /* --- local time (UTC+10, no DST) --- */
  HudLocal lt = hudLocalFromEpoch(epochFor(2026, 12, 14, 17, 5));
  CHECK(lt.ymd == 20261214 && lt.minutes == 17 * 60 + 5 && lt.wday == 1);   /* Monday */
  lt = hudLocalFromEpoch(epochFor(2026, 7, 1, 0, 0));                       /* winter: still +10 */
  CHECK(lt.ymd == 20260701 && lt.minutes == 0);
  lt = hudLocalFromEpoch((int64_t)1798725600);                               /* 2026-12-31T14:00Z = 2027-01-01 00:00 AEST */
  CHECK(lt.ymd == 20270101 && lt.minutes == 0 && lt.wday == 5);
  lt = hudLocalFromEpoch(epochFor(2028, 2, 29, 23, 59));
  CHECK(lt.ymd == 20280229 && lt.minutes == 23 * 60 + 59);

  /* --- nudge slots + decision --- */
  CHECK(hudNudgeSlot(15 * 60 + 59) == -1 && hudNudgeSlot(16 * 60) == 0 && hudNudgeSlot(16 * 60 + 44) == 0);
  CHECK(hudNudgeSlot(16 * 60 + 45) == 1 && hudNudgeSlot(17 * 60 + 30) == 2 && hudNudgeSlot(18 * 60 + 15) == 3);
  CHECK(hudNudgeSlot(18 * 60 + 59) == 3 && hudNudgeSlot(19 * 60) == -1 && hudNudgeSlot(3 * 60) == -1);
  HudNudgeIn in = base(16 * 60);
  CHECK(hudNudgeDue(&in) == 0);
  in = base(15 * 60 + 59); CHECK(hudNudgeDue(&in) == -1);
  in = base(19 * 60); CHECK(hudNudgeDue(&in) == -1);
  in = base(23 * 60); CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.enabled = 0; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.timeOk = 0; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.idle = 0; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.snoozed = 1; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.days = 0x7F & ~(1 << 1); CHECK(hudNudgeDue(&in) == -1);   /* Monday not a training day */
  in = base(17 * 60); in.quietYmd = 20261214; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.quietYmd = 20261213; CHECK(hudNudgeDue(&in) == 1);        /* yesterday's skip expired */
  in = base(17 * 60); in.suppressYmd = 20261214; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.lastWorkoutYmd = 20261214; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60); in.lastWorkoutYmd = 20261213; CHECK(hudNudgeDue(&in) == 1);
  /* at most 4 per day, each slot once */
  in = base(16 * 60 + 50); in.shownYmd = 20261214; in.shownMask = 0x03; CHECK(hudNudgeDue(&in) == -1);
  in = base(17 * 60 + 31); in.shownYmd = 20261214; in.shownMask = 0x03; CHECK(hudNudgeDue(&in) == 2);
  in = base(18 * 60 + 20); in.shownYmd = 20261214; in.shownMask = 0x0F; CHECK(hudNudgeDue(&in) == -1);
  in = base(16 * 60); in.shownYmd = 20261213; in.shownMask = 0x0F; CHECK(hudNudgeDue(&in) == 0);   /* new day resets */
  { int shown = 0; uint8_t mask = 0; for (int m = 0; m < 24 * 60; m++) { in = base(m); in.shownYmd = 20261214; in.shownMask = mask; int k = hudNudgeDue(&in); if (k >= 0) { mask |= (uint8_t)(1u << k); shown++; } } CHECK(shown == 4 && mask == 0x0F); }

  /* --- log lines --- */
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"session\",\"id\":\"x\",\"date\":\"2026-12-14\",\"ex\":[]}") == 20261214);
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"cardio\",\"date\":\"2026-12-14\"}") == 20261214);
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"session\",\"session\":\"baseline\",\"date\":\"2026-12-01\"}") == 20261201);
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"body\",\"date\":\"2026-12-14\"}") == 0);
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"session\",\"date\":\"2026-12-14\",\"deleted\":true}") == 0);
  CHECK(hudWorkoutYmdFromLine("{\"t\":\"session\",\"date\":\"2026-13-14\"}") == 0);
  CHECK(hudWorkoutYmdFromLine("garbage") == 0);

  /* --- rest + cheer timing --- */
  CHECK(hudRestSecondsLeft(1000, 91000) == 90 && hudRestSecondsLeft(1001, 91000) == 90 && hudRestSecondsLeft(90001, 91000) == 1);
  CHECK(hudRestSecondsLeft(91000, 91000) == 0 && hudRestSecondsLeft(95000, 91000) == 0);
  CHECK(hudRestSecondsLeft(0xFFFFF000u, 0x00000400u) == 6);   /* millis() wrap: 5120 ms left */
  CHECK(hudRestBarW(90000, 90000) == 272 && hudRestBarW(45000, 90000) == 136 && hudRestBarW(100, 90000) == 10 && hudRestBarW(0, 90000) == 0);
  { int xs[3], dg[3];
    CHECK(hudDigitCells(9, xs, dg) == 1 && xs[0] == 118 && dg[0] == 9);
    CHECK(hudDigitCells(45, xs, dg) == 2 && xs[0] == 76 && xs[1] == 160 && dg[0] == 4 && dg[1] == 5);
    CHECK(hudDigitCells(120, xs, dg) == 3 && xs[0] == 34 && xs[1] == 118 && xs[2] == 202 && dg[0] == 1 && dg[2] == 0); }
  CHECK(HUD_SEG[8] == 0x7F && HUD_SEG[1] == 0x06);
  CHECK(hudCheerOffset(0, 0) == 0.0f && hudCheerOffset(0, 300) <= -17.9f && hudCheerOffset(0, 1000) == 0.0f);
  CHECK(hudCheerOffset(1, 350) <= -27.9f && hudCheerOffset(1, 1100) <= -11.9f && hudCheerOffset(1, 1500) == 0.0f);
  { float mn = 0; for (uint32_t t = 0; t < 1000; t++) { float o = hudCheerOffset(0, t); if (o < mn) mn = o; CHECK(o <= 0.0f); } CHECK(mn >= -18.01f); }

  if (fails) { printf("%d FAILED\n", fails); return 1; }
  printf("HUD_HOST_TEST_OK\n");
  return 0;
}
