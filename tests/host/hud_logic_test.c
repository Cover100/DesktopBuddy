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
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Chest-supported DB row long name\"}", &ev) && strlen(ev.next) == 24 && ev.next[23] == '.');
  CHECK(hudParseEvent("{\"event\":\"rest_start\",\"s\":60,\"next\":\"Caf\\u00e9 \\\"x\\\"\"}", &ev) && strcmp(ev.next, "Caf? \"x\"") == 0);
  CHECK(hudParseEvent("{\"event\":\"set_done\"}", &ev) && ev.type == HUD_EV_SET_DONE);
  CHECK(hudParseEvent("{\"event\":\"pr\"}", &ev) && ev.type == HUD_EV_PR);
  CHECK(hudParseEvent("{\"event\":\"rest_end\"}", &ev) && ev.type == HUD_EV_REST_END);
  CHECK(hudParseEvent("{\"event\":\"workout_start\"}", &ev) && ev.type == HUD_EV_WORKOUT_START);
  CHECK(hudParseEvent("{\"event\":\"nudge_dismiss\"}", &ev) && ev.type == HUD_EV_NUDGE_DISMISS);
  CHECK(!hudParseEvent("{\"event\":\"explode\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":\"workout_started_x\"}", &ev));
  CHECK(!hudParseEvent("{\"event\":42}", &ev));
  CHECK(!hudParseEvent("{}", &ev));
  CHECK(!hudParseEvent("", &ev));
  CHECK(!hudParseEvent(NULL, &ev));

  /* --- settings --- */
  HudSettings s = {1, 1, 1, 0, 0x7F};
  CHECK(hudApplySettings("{\"rest\":false}", &s, 20261214) && s.rest == 0 && s.cheer == 1);
  CHECK(hudApplySettings("{\"quiet_today\":true,\"days\":62}", &s, 20261214) && s.quiet_ymd == 20261214 && s.days == 62);
  CHECK(hudApplySettings("{\"quiet_today\":false}", &s, 20261214) && s.quiet_ymd == 0);
  CHECK(!hudApplySettings("{\"quiet_today\":true}", &s, 0));          /* no clock: cannot date it */
  CHECK(!hudApplySettings("{\"nudge\":\"yes\"}", &s, 20261214));
  CHECK(!hudApplySettings("{\"days\":128}", &s, 20261214));
  CHECK(!hudApplySettings("{\"other\":1}", &s, 20261214));
  CHECK(s.nudge == 1);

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
