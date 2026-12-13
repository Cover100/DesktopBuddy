// Slice 6 host unit tests for buddy_compact_core.h (scanner, select, skip rules, eligibility, trigger).
#include <stdio.h>
#include "../../xiao/buddy_workout/buddy_compact_core.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static char outb[CMP_MAX_FILE + 1], lineb[CMP_MAX_LINE], rejb[CMP_REJ_CAP];
static CmpEntry idx[CMP_MAX_LINES + 8];
static int run(const char *in, uint32_t n, CmpStats *st, uint32_t idxCap) {
  uint32_t rl = 0;
  return cmpCompactBuf(in, n, outb, sizeof(outb), lineb, idx, idxCap, rejb, sizeof(rejb), &rl, st);
}
static int scan(const char *s, uint64_t *k, uint32_t *d, int *del) { return cmpScanLine(s, strlen(s), k, d, del); }

int main(void) {
  uint64_t k1, k2; uint32_t d; int del;
  // nested keys and notes that look like keys must not be picked up
  CHECK(scan("{\"t\":\"session\",\"id\":\"a\",\"date\":\"2026-11-03\",\"sets\":[{\"t\":\"x\",\"id\":\"zz\"}],\"notes\":\"\\\"t\\\":\\\"meal\\\" {\"}", &k1, &d, &del) == CMP_LINE_OK);
  CHECK(d == 20261103 && del == 0);
  CHECK(scan("{\"id\":\"a\",\"t\":\"session\"}", &k2, &d, &del) == CMP_LINE_OK);
  CHECK(k1 == k2 && d == 0);
  CHECK(scan("{\"t\":\"session\",\"id\":\"a\",\"deleted\":true}", &k2, &d, &del) == CMP_LINE_OK && del == 1 && k1 == k2);
  CHECK(scan("{\"t\":\"meal\",\"id\":\"a\"}", &k2, &d, &del) == CMP_LINE_OK && k1 != k2);
  // last duplicate key wins, like JSON.parse
  CHECK(scan("{\"t\":\"x\",\"id\":\"a\",\"t\":\"session\"}", &k2, &d, &del) == CMP_LINE_OK && k1 == k2);
  // CRLF and surrounding whitespace are accepted (the SPA trims them)
  CHECK(scan("{\"t\":\"session\",\"id\":\"a\"}\r", &k2, &d, &del) == CMP_LINE_OK && k1 == k2);
  // rejects: torn, junk, invalid literals, unbalanced, missing / non-string t or id, trailing junk, raw control chars
  const char *bad[] = { "{\"t\":\"session\",\"id\":\"a\"", "garbage", "{\"t\":\"s\",\"id\":\"a\",\"x\":tru}",
    "{\"t\":\"s\",\"id\":\"a\",\"x\":[1,2}", "{\"t\":\"s\"}", "{\"t\":\"s\",\"id\":5}", "{\"t\":\"s\",\"id\":\"a\"}x",
    "{\"t\":\"s\",\"id\":\"a\tb\"}", "[1,2]", "{\"t\":\"s\",\"id\":\"a\",}", "{\"t\":\"s\",\"id\":\"a\",\"n\":01}",
    "{\"t\":\"s\",\"id\":\"a\",\"n\":1.}", "{\"t\":\"s\",\"id\":\"a\",\"s\":\"\\x\"}", "{\"t\":\"s\",\"id\":\"a\",\"n\":-}" };
  for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) { if (scan(bad[i], &k2, &d, &del) != CMP_LINE_REJECT) { printf("bad[%u] accepted\n", i); fails++; } }
  CHECK(scan("{\"t\":\"s\",\"id\":\"a\",\"n\":-1.5e+3,\"z\":null,\"f\":false,\"o\":{},\"a\":[]}", &k2, &d, &del) == CMP_LINE_OK);
  // escaped t / id => the whole file is skipped, never guessed
  CHECK(scan("{\"t\":\"session\",\"id\":\"a\\u0062\"}", &k2, &d, &del) == CMP_LINE_ESCAPED);
  // depth limit
  char deep[200]; strcpy(deep, "{\"t\":\"s\",\"id\":\"a\",\"x\":"); for (int i = 0; i < 40; i++) strcat(deep, "["); for (int i = 0; i < 40; i++) strcat(deep, "]"); strcat(deep, "}");
  CHECK(scan(deep, &k2, &d, &del) == CMP_LINE_REJECT);

  CmpStats st;
  // empty and 1-line files are no-ops
  CHECK(run("", 0, &st, CMP_MAX_LINES) == CMP_RES_NOOP);
  const char *one = "{\"t\":\"s\",\"id\":\"a\"}\n";
  CHECK(run(one, (uint32_t)strlen(one), &st, CMP_MAX_LINES) == CMP_RES_NOOP);
  // supersede + tombstone + torn tail + date sort (date-less first)
  const char *f = "{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-09\",\"v\":1}\n"
                  "{\"t\":\"s\",\"id\":\"a\",\"date\":\"2026-11-02\",\"v\":1}\n"
                  "{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-09\",\"v\":2}\n"
                  "{\"t\":\"s\",\"id\":\"a\",\"deleted\":true}\n"
                  "{\"t\":\"s\",\"id\":\"c\",\"date\":\"2026-11-01\"}\n"
                  "{\"t\":\"s\",\"id\":\"d\",\"da";
  CHECK(run(f, (uint32_t)strlen(f), &st, CMP_MAX_LINES) == CMP_RES_REWRITE);
  const char *want = "{\"t\":\"s\",\"id\":\"a\",\"deleted\":true}\n"
                     "{\"t\":\"s\",\"id\":\"c\",\"date\":\"2026-11-01\"}\n"
                     "{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-09\",\"v\":2}\n";
  CHECK(st.outBytes == strlen(want) && !memcmp(outb, want, strlen(want)));
  CHECK(st.rejects == 1 && st.survivors == 3 && st.lines == 6);
  // idempotence: compacting the output again is a no-op
  static char again[4096]; memcpy(again, outb, st.outBytes); uint32_t an = st.outBytes;
  CHECK(run(again, an, &st, CMP_MAX_LINES) == CMP_RES_NOOP);
  // >8 KB line is rejected
  static char big[9000 + 64]; strcpy(big, "{\"t\":\"s\",\"id\":\"z\",\"n\":\""); size_t bl = strlen(big);
  memset(big + bl, 'x', 9000); bl += 9000; memcpy(big + bl, "\"}\n", 3); bl += 3;
  CHECK(run(big, (uint32_t)bl, &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.rejects == 1 && st.survivors == 0);
  // too many lines => skip (never truncate)
  static char many[CMP_MAX_LINES * 24 + 64]; uint32_t mn = 0;
  for (unsigned i = 0; i < CMP_MAX_LINES + 1; i++) mn += (uint32_t)sprintf(many + mn, "{\"t\":\"s\",\"id\":\"%u\"}\n", i);
  CHECK(run(many, mn, &st, CMP_MAX_LINES) == CMP_RES_SKIP && st.skip == CMP_SKIP_TOO_MANY);
  // small saving below 512 B and 5% => no rewrite
  CHECK(cmpShouldRewrite(100, 0, 0, 0, 99, 1, 0, 20000, 19800) == 0);
  CHECK(cmpShouldRewrite(100, 0, 0, 0, 90, 1, 0, 20000, 18000) == 1);
  CHECK(cmpShouldRewrite(10, 0, 0, 0, 9, 1, 0, 2000, 1800) == 1);   // 10% saved
  CHECK(cmpShouldRewrite(10, 0, 0, 0, 10, 1, 1, 2000, 2000) == 1);  // rejects always rewrite

  // CRLF: kept, \r trimmed, written back with LF (even when nothing else changes)
  {
    const char *crlf = "{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-02\"}\r\n{\"t\":\"s\",\"id\":\"a\",\"date\":\"2026-11-01\"}\r\n\r\n";
    const char *lf = "{\"t\":\"s\",\"id\":\"a\",\"date\":\"2026-11-01\"}\n{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-02\"}\n";
    CHECK(run(crlf, (uint32_t)strlen(crlf), &st, CMP_MAX_LINES) == CMP_RES_REWRITE);
    CHECK(st.outBytes == strlen(lf) && !memcmp(outb, lf, strlen(lf)) && !memchr(outb, '\r', st.outBytes));
    const char *one = "{\"t\":\"s\",\"id\":\"a\"}\r\n";   // single CRLF line, nothing else to do: still normalised
    CHECK(run(one, (uint32_t)strlen(one), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.outBytes == strlen(one) - 1 && outb[st.outBytes - 1] == '\n');
    CHECK(run(lf, (uint32_t)strlen(lf), &st, CMP_MAX_LINES) == CMP_RES_NOOP);
  }
  // skipped-for-escaped bookkeeping: skipped at size S blocks only while the size is S
  CHECK(cmpEligible(1, 1, 60000, 0, 60000, 1u << 22) == 0);
  CHECK(cmpEligible(1, 1, 60001, 0, 60000, 1u << 22) == 1);
  // N6 (Hale PR #6): a last line without '\n' that validates is kept (restored backups), a torn one is rejected
  {
    const char *rs = "{\"t\":\"s\",\"id\":\"a\",\"date\":\"2026-11-03\"}\n{\"t\":\"s\",\"id\":\"b\",\"date\":\"2026-11-04\"}\n{\"t\":\"s\",\"id\":\"c\",\"date\":\"2026-11-05\"}";
    CHECK(run(rs, (uint32_t)strlen(rs), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.rejects == 0 && st.survivors == 3);
    CHECK(st.outBytes == strlen(rs) + 1 && outb[st.outBytes - 1] == '\n' && !memcmp(outb, rs, strlen(rs)));
    const char *sup = "{\"t\":\"s\",\"id\":\"a\",\"v\":1}\n{\"t\":\"s\",\"id\":\"a\",\"v\":2}";   // superseding tail wins
    CHECK(run(sup, (uint32_t)strlen(sup), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.rejects == 0 && st.survivors == 1);
    CHECK(st.outBytes == 25 && !memcmp(outb, "{\"t\":\"s\",\"id\":\"a\",\"v\":2}\n", 25));
    const char *torn = "{\"t\":\"s\",\"id\":\"a\"}\n{\"t\":\"s\",\"id\":\"b\"";
    CHECK(run(torn, (uint32_t)strlen(torn), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.rejects == 1 && st.survivors == 1);
    const char *notid = "{\"t\":\"s\",\"id\":\"a\"}\n{\"x\":1}";          // valid JSON but no t/id: rejected
    CHECK(run(notid, (uint32_t)strlen(notid), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.rejects == 1);
    const char *lone = "{\"t\":\"s\",\"id\":\"a\"}";
    CHECK(run(lone, (uint32_t)strlen(lone), &st, CMP_MAX_LINES) == CMP_RES_REWRITE && st.outBytes == strlen(lone) + 1);
  }
  // N7: the reject list never cuts a line at the 4 KB cap; cmpRejFit trims to whole lines
  {
    static char rf[3 * 1500 + 16]; uint32_t rn = 0;
    for (int i = 0; i < 3; i++) { memset(rf + rn, 'j', 1499); rn += 1499; rf[rn++] = '\n'; }   // 3 junk lines of 1500 B
    CmpStats s2; uint32_t rl = 0;
    CHECK(cmpCompactBuf(rf, rn, outb, sizeof(outb), lineb, idx, CMP_MAX_LINES, rejb, sizeof(rejb), &rl, &s2) == CMP_RES_REWRITE);
    CHECK(s2.rejects == 3 && rl == 3000 && rejb[rl - 1] == '\n');   // third line (would cross 4096) dropped whole
    CHECK(cmpRejFit("aa\nbbb\ncc\n", 10, 8) == 7 && cmpRejFit("aa\nbbb\n", 7, 7) == 7 && cmpRejFit("aaaa\n", 5, 3) == 0);
  }
  // eligibility
  CHECK(cmpMonthClosed(2026, 11, 20261201) == 0);
  CHECK(cmpMonthClosed(2026, 11, 20261202) == 1);
  CHECK(cmpMonthClosed(2026, 12, 20270101) == 0 && cmpMonthClosed(2026, 12, 20270102) == 1);
  CHECK(cmpMonthClosed(2026, 12, 20261214) == 0 && cmpMonthClosed(2026, 11, 0) == 0);
  CHECK(cmpEligible(1, 1, 60000, 0, 0, 60000 + 16384) == 1);
  CHECK(cmpEligible(1, 1, 60000, 0, 0, 60000 + 16383) == 0);
  CHECK(cmpEligible(1, 1, 400000, 0, 0, 400000 + 99999) == 0 && cmpEligible(1, 1, 400000, 0, 0, 500000) == 1);
  CHECK(cmpEligible(1, 1, 60000, 60000, 0, 1u << 22) == 0);   // marker == size: already compacted
  CHECK(cmpEligible(1, 0, 60000, 0, 0, 1u << 22) == 0 && cmpEligible(0, 1, 60000, 0, 0, 1u << 22) == 0);
  CHECK(cmpEligible(1, 1, CMP_MAX_FILE + 1, 0, 0, 1u << 22) == 0);

  // trigger
  CmpTrigger t; memset(&t, 0, sizeof(t));
  t.timeOk = 1; t.msSinceWake = 700000; t.msSinceHttp = 700000; t.largestInternal = 40000; t.localMinutes = 14 * 60;
  CHECK(cmpTriggerOk(&t) == 1);               // idle >= 10 min
  t.msSinceHttp = 40000; CHECK(cmpTriggerOk(&t) == 0);
  t.localMinutes = 2 * 60; CHECK(cmpTriggerOk(&t) == 1);    // night window
  t.msSinceHttp = 20000; CHECK(cmpTriggerOk(&t) == 0);
  t.msSinceHttp = 40000; t.msSinceWake = 30000; CHECK(cmpTriggerOk(&t) == 0);
  t.msSinceWake = 70000; t.voice = 1; CHECK(cmpTriggerOk(&t) == 0);
  t.voice = 0; t.softap = 1; CHECK(cmpTriggerOk(&t) == 0);
  t.softap = 0; t.largestInternal = 30000; CHECK(cmpTriggerOk(&t) == 0);
  t.largestInternal = 40000; t.localMinutes = 5 * 60; CHECK(cmpTriggerOk(&t) == 0);
  CHECK(cmpShouldAbort(0, 0, 5, 5, 1, 1) == 0 && cmpShouldAbort(0, 0, 5, 6, 1, 1) == 1 && cmpShouldAbort(1, 0, 5, 5, 1, 1) == 1 && cmpShouldAbort(0, 0, 5, 5, 1, 2) == 1);

  if (fails) { printf("%d failure(s)\n", fails); return 1; }
  printf("compact core: all checks passed\n");
  return 0;
}
