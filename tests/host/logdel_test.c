// History delete + seed cleanup host tests for buddy_compact_core.h (cmpDropKey, cmpIsSeedLine, CmpFilter).
// Built by tests/test_history_delete.py with -Wall -Wextra -Werror (and once under ASan/UBSan).
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <pthread.h>
#include <sched.h>
#include "../../xiao/buddy_workout/buddy_compact_core.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static char outb[CMP_MAX_FILE + 1], out2[CMP_MAX_FILE + 1], lineb[CMP_MAX_LINE + 1], rejb[CMP_REJ_CAP];
static CmpEntry idx[CMP_MAX_LINES + 8];

static int filt(const char *in, char *out, uint32_t *n, CmpDropFn f, void *ctx) {
  return cmpFilterBuf(in, (uint32_t)strlen(in), out, CMP_MAX_FILE, n, lineb, f, ctx);
}
static int seed(const char *s) { return cmpIsSeedLine(s, strlen(s), NULL); }
static int has(const char *buf, uint32_t n, const char *needle) {
  size_t L = strlen(needle);
  for (uint32_t i = 0; i + L <= n; i++) if (!memcmp(buf + i, needle, L)) return 1;
  return 0;
}

// Current main's real session line (sessionLine() in app1.js), 14 Dec 2026, Monday upper_a.
#define REAL14 "{\"t\":\"session\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\",\"day\":\"mon\",\"session\":\"upper_a\",\"started_at\":\"2026-12-14T17:02:10+10:00\",\"duration_min\":41,\"effort_rpe\":7,\"energy\":null,\"notes\":\"src baseline? \\\"src\\\":\\\"baseline\\\"\",\"warmup\":{\"status\":\"done\",\"items\":[\"wu_wgs\"]},\"cooldown\":{\"status\":\"partial\",\"items\":[]},\"ex\":[{\"ex\":\"pullup\",\"sets\":[{\"reps\":8,\"completed\":true},{\"reps\":7,\"completed\":true}]},{\"ex\":\"db_row_1arm\",\"sets\":[{\"reps_r\":10,\"reps_l\":9,\"weight_kg\":20,\"completed\":true}]}],\"week_start\":\"2026-12-14\"}"
#define SEED_S "{\"t\":\"session\",\"id\":\"20261213-baseline\",\"date\":\"2026-12-13\",\"day\":\"sun\",\"session\":\"baseline\",\"src\":\"baseline\",\"ex\":[{\"ex\":\"pullup\",\"sets\":[{\"reps\":7,\"completed\":true}]}]}"
#define SEED_B "{\"t\":\"body\",\"id\":\"20261213-body\",\"date\":\"2026-12-13\",\"weight_kg\":71.7,\"src\":\"baseline\"}"
#define REAL15 "{\"t\":\"cardio\",\"id\":\"20261216-cardio_a\",\"date\":\"2026-12-16\",\"session\":\"cardio_a\",\"mode\":\"zone2_walk\",\"duration_min\":30}"
#define REALBODY13 "{\"t\":\"body\",\"id\":\"20261213-body\",\"date\":\"2026-12-13\",\"weight_kg\":72.0}"

struct Shared { pthread_mutex_t mu; char file[1 << 17]; uint32_t n; int appended; volatile int done; };
// appender: 400 lines, every 4th one is another line of the record being deleted
static void *appender(void *p) {
  struct Shared *s = (struct Shared *)p;
  for (int i = 0; i < 400; i++) {
    char l[96]; int k = i % 4 == 3 ? snprintf(l, sizeof(l), "{\"t\":\"session\",\"id\":\"victim\",\"date\":\"2026-11-01\",\"n\":%d}\n", i)
                                   : snprintf(l, sizeof(l), "{\"t\":\"session\",\"id\":\"a%03d\",\"date\":\"2026-11-%02d\"}\n", i, 1 + i % 28);
    pthread_mutex_lock(&s->mu);   // storeAppendLogLine runs under g_fs_mutex
    memcpy(s->file + s->n, l, (size_t)k); s->n += (uint32_t)k; s->appended++;
    pthread_mutex_unlock(&s->mu);
    sched_yield();
  }
  s->done = 1;
  return NULL;
}
static char dlb[CMP_MAX_LINE + 1], dob[1 << 17];
static int deleteOnce(struct Shared *s) {
  CmpKeyMatch km = { "session", "victim" };
  pthread_mutex_lock(&s->mu);   // hLogDelete: the whole read-filter-commit runs under g_fs_mutex
  uint32_t on = 0, n0 = s->n;
  int r = cmpFilterBuf(s->file, n0, dob, sizeof(dob), &on, dlb, cmpDropKey, &km);
  sched_yield();                // widen the read -> commit window (harmless under the lock)
  if (r > 0) { memcpy(s->file, dob, on); s->n = on; }
  pthread_mutex_unlock(&s->mu);
  return r;
}
static void *deleter(void *p) {
  struct Shared *s = (struct Shared *)p;
  while (!s->done) deleteOnce(s);
  return NULL;
}
static void *compactor(void *p) {
  struct Shared *s = (struct Shared *)p;
  static char lb[CMP_MAX_LINE], ob[1 << 17], rj[64];
  static CmpEntry ix[1024];
  while (!s->done) {
    pthread_mutex_lock(&s->mu);   // compactTaskFn holds g_fs_mutex for the whole run
    CmpStats st; uint32_t rl = 0;
    if (cmpCompactBuf(s->file, s->n, ob, sizeof(ob), lb, ix, 1024, rj, sizeof(rj), &rl, &st) == CMP_RES_REWRITE) { memcpy(s->file, ob, st.outBytes); s->n = st.outBytes; }
    pthread_mutex_unlock(&s->mu);
    sched_yield();
  }
  return NULL;
}


// ---- N7: delete order across months, driven through the same cmpDeleteWorkoutRun the store uses ----
// In-memory month files; monthOp() is the store's per-month filter (count / rewrite) with power-cut injection:
// after failAfter month commits every further rewrite fails (-1) and the file it would have replaced stays as it was.
struct Months { char buf[4][2048]; int n; int commits; int failAfter; int order[8]; int nOrder; };
static int monthOp(int idx, int write, CmpWorkoutDel *k, void *ctx) {
  struct Months *m = (struct Months *)ctx;
  static char tmp[2048], ln[CMP_MAX_LINE + 1];
  uint32_t on = 0;
  if (write && m->commits >= m->failAfter) return -1;
  int r = cmpFilterBuf(m->buf[idx], (uint32_t)strlen(m->buf[idx]), tmp, sizeof(tmp), &on, ln, cmpDropWorkout, k);
  if (write && r > 0) { memcpy(m->buf[idx], tmp, on); m->buf[idx][on] = 0; m->commits++; if (m->nOrder < 8) m->order[m->nOrder++] = idx; }
  return r;
}
#define NYE_S "{\"t\":\"session\",\"id\":\"20261231-upper_push\",\"date\":\"2026-12-31\",\"session\":\"upper_push\"}\n"
#define NYE_S2 "{\"t\":\"session\",\"id\":\"20261231-upper_push\",\"date\":\"2027-01-01\",\"session\":\"upper_push\"}\n"
#define NYE_C "{\"t\":\"cardio\",\"id\":\"20261231-upper_push\",\"date\":\"2027-01-01\",\"session\":\"upper_push\",\"duration_min\":20}\n"
#define DEC_N "{\"t\":\"session\",\"id\":\"20261230-lower_b\",\"date\":\"2026-12-30\"}\n"
#define JAN_N "{\"t\":\"cardio\",\"id\":\"20270102-cardio_a\",\"date\":\"2027-01-02\"}\n"
static void nyeInit(struct Months *m, int failAfter) {
  memset(m, 0, sizeof(*m));
  m->n = 2; m->failAfter = failAfter;
  strcpy(m->buf[0], DEC_N NYE_S);            // 2026-12 holds the session
  strcpy(m->buf[1], NYE_C JAN_N);            // 2027-01 holds only its cardio (no session line)
}
static void testDeleteOrder(void) {
  struct Months m; int prim, touched, err, rem;
  const char *id = "20261231-upper_push";
  // no failure: Jan (no session line) is rewritten first, Dec (the session) last; neighbours byte-intact
  nyeInit(&m, 99);
  rem = cmpDeleteWorkoutRun(m.n, monthOp, &m, id, &prim, &touched, &err);
  CHECK(rem == 2 && prim == 1 && touched == 2 && !err);
  CHECK(m.nOrder == 2 && m.order[0] == 1 && m.order[1] == 0);
  CHECK(!strcmp(m.buf[0], DEC_N) && !strcmp(m.buf[1], JAN_N));
  // power cut / failure after the first month commit: the session is STILL THERE, only the cardio is gone
  nyeInit(&m, 1);
  rem = cmpDeleteWorkoutRun(m.n, monthOp, &m, id, &prim, &touched, &err);
  CHECK(err && rem == 0);
  CHECK(has(m.buf[0], (uint32_t)strlen(m.buf[0]), "\"t\":\"session\",\"id\":\"20261231-upper_push\""));   // session survives
  CHECK(!has(m.buf[1], (uint32_t)strlen(m.buf[1]), "20261231-upper_push") && has(m.buf[1], (uint32_t)strlen(m.buf[1]), "20270102-cardio_a"));
  // retry (power back): finds the session (not a 404) and removes what is left of the workout
  m.failAfter = 99; m.commits = 0; m.nOrder = 0;
  rem = cmpDeleteWorkoutRun(m.n, monthOp, &m, id, &prim, &touched, &err);
  CHECK(!err && prim == 1 && rem == 1 && touched == 1);
  CHECK(!strcmp(m.buf[0], DEC_N) && !strcmp(m.buf[1], JAN_N));
  // unknown id: nothing written at all (404), even though a cardio with that id exists
  nyeInit(&m, 99); strcpy(m.buf[0], DEC_N);
  rem = cmpDeleteWorkoutRun(m.n, monthOp, &m, id, &prim, &touched, &err);
  CHECK(rem == 0 && prim == 0 && !err && m.commits == 0 && has(m.buf[1], (uint32_t)strlen(m.buf[1]), "20261231-upper_push"));
  // a session whose own lines span both months: both rewritten
  nyeInit(&m, 99); strcpy(m.buf[1], NYE_S2 JAN_N);
  rem = cmpDeleteWorkoutRun(m.n, monthOp, &m, id, &prim, &touched, &err);
  CHECK(rem == 2 && prim == 2 && touched == 2 && !err && !strcmp(m.buf[0], DEC_N) && !strcmp(m.buf[1], JAN_N));
}

int main(void) {
  uint32_t n = 0, n2 = 0;
  // ---- A: seed markers ----
  CHECK(seed(SEED_S) && seed(SEED_B));
  CHECK(!seed(REAL14) && !seed(REAL15));
  CHECK(!seed(REALBODY13));                                   // same id/date as the seed body, no marker: kept
  CHECK(!seed("{\"t\":\"session\",\"id\":\"20261214-upper_a\",\"ex\":[{\"src\":\"baseline\"}]}"));   // nested only
  CHECK(!seed("{\"t\":\"session\",\"id\":\"x\",\"session\":\"baseline\"}"));                      // no marker, other id
  CHECK(seed("{\"t\":\"session\",\"id\":\"20261213-baseline\"}"));                                 // seed id alone
  CHECK(!seed("{\"t\":\"cardio\",\"id\":\"20261213-baseline\"}"));                                 // seed id is a session id
  CHECK(!seed("{\"t\":\"session\",\"id\":\"20261213-baseline\""));                                 // torn: never matched
  CHECK(!seed("{\"t\":\"body\",\"id\":\"b\",\"src\":\"base\\u006cine\"}"));                        // escaped: never matched
  CHECK(!seed("{\"t\":\"body\",\"id\":\"b\",\"src\":\"baseline2\"}"));
  // mixed fixture: real lines are byte-identical afterwards, in order, and a second pass is a no-op
  const char *mix = SEED_S "\n" REALBODY13 "\n" SEED_B "\r\n" REAL14 "\n\n" REAL15;   // CRLF seed, blank line, no final \n
  CHECK(filt(mix, outb, &n, cmpIsSeedLine, NULL) == 2);
  const char *want = REALBODY13 "\n" REAL14 "\n\n" REAL15 "\n";
  CHECK(n == strlen(want) && !memcmp(outb, want, n));
  outb[n] = 0;
  CHECK(filt(outb, out2, &n2, cmpIsSeedLine, NULL) == 0 && n2 == n && !memcmp(out2, outb, n));

  // ---- B: delete by key ----
  CmpKeyMatch km = { "session", "20261214-upper_a" };
  const char *day = REAL14 "\n" REAL15 "\n{\"t\":\"cardio\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\"}\n"
                    "{\"t\":\"session\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\",\"effort_rpe\":8}\n"
                    "{\"id\":\"20261214-upper_a\",\"t\":\"session\",\"deleted\":true}\n"
                    "{\"t\":\"session\",\"id\":\"20261214-upper_a2\",\"date\":\"2026-12-14\"}\n"
                    "{\"t\":\"session\",\"id\":\"x\",\"notes\":\"\\\"t\\\":\\\"session\\\",\\\"id\\\":\\\"20261214-upper_a\\\"\"}\n";
  CHECK(filt(day, outb, &n, cmpDropKey, &km) == 3);          // every line of that record (edit + tombstone too)
  const char *keep = REAL15 "\n{\"t\":\"cardio\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\"}\n"
                     "{\"t\":\"session\",\"id\":\"20261214-upper_a2\",\"date\":\"2026-12-14\"}\n"
                     "{\"t\":\"session\",\"id\":\"x\",\"notes\":\"\\\"t\\\":\\\"session\\\",\\\"id\\\":\\\"20261214-upper_a\\\"\"}\n";
  CHECK(n == strlen(keep) && !memcmp(outb, keep, n));        // neighbours byte-intact
  CHECK(filt(REAL15 "\n", outb, &n, cmpDropKey, &km) == 0);   // unknown in this month -> 0 (404 overall)
  // cross-month session: started 31 Dec, saved 1 Jan -> lines in both files, each filtered
  CmpKeyMatch nye = { "session", "20261231-upper_push" };
  CHECK(filt("{\"t\":\"session\",\"id\":\"20261231-upper_push\",\"date\":\"2026-12-31\"}\n" REAL15 "\n", outb, &n, cmpDropKey, &nye) == 1 && n == strlen(REAL15) + 1);
  CHECK(filt("{\"t\":\"session\",\"id\":\"20261231-upper_push\",\"date\":\"2027-01-01\"}\n", outb, &n, cmpDropKey, &nye) == 1 && n == 0);
  // over-long line: error, the caller leaves the file untouched
  static char big[CMP_MAX_LINE + 64];
  memset(big, 'x', sizeof(big) - 1); big[sizeof(big) - 1] = 0;
  CHECK(filt(big, outb, &n, cmpDropKey, &km) == -1);
  // argument validation (DELETE /api/log?t=&id=)
  CHECK(cmpDeleteArgsOk("session", "20261214-upper_a") && cmpDeleteArgsOk("cardio", "20261216-cardio_ax"));
  CHECK(!cmpDeleteArgsOk("body", "20261214-body") && !cmpDeleteArgsOk("session", "") && !cmpDeleteArgsOk("session", "a b"));
  CHECK(!cmpDeleteArgsOk("session", "a\"b") && !cmpDeleteArgsOk("session", "0123456789012345678901234567890123456789x"));

  // ---- delete vs compaction ordering: either order gives the same file, the record is gone in both ----
  const char *mon = "{\"t\":\"session\",\"id\":\"b\",\"date\":\"2026-11-05\"}\n"
                    "{\"t\":\"session\",\"id\":\"20261103-upper_a\",\"date\":\"2026-11-03\"}\n"
                    "{\"t\":\"session\",\"id\":\"a\",\"date\":\"2026-11-02\"}\n"
                    "{\"t\":\"session\",\"id\":\"20261103-upper_a\",\"date\":\"2026-11-03\",\"notes\":\"edit\"}\n"
                    "{\"t\":\"session\",\"id\":\"b\",\"date\":\"2026-11-05\",\"effort_rpe\":6}\n";
  CmpKeyMatch nov = { "session", "20261103-upper_a" };
  CmpStats st; uint32_t rl = 0;
  // order 1: compact, then delete
  CHECK(cmpCompactBuf(mon, (uint32_t)strlen(mon), out2, sizeof(out2), lineb, idx, CMP_MAX_LINES, rejb, sizeof(rejb), &rl, &st) == CMP_RES_REWRITE);
  out2[st.outBytes] = 0;
  static char o1[4096], o2[4096]; uint32_t n1 = 0, nn2 = 0;
  CHECK(filt(out2, o1, &n1, cmpDropKey, &nov) == 1);
  // order 2: delete, then compact
  CHECK(filt(mon, outb, &n, cmpDropKey, &nov) == 2);
  CHECK(cmpCompactBuf(outb, n, o2, sizeof(o2), lineb, idx, CMP_MAX_LINES, rejb, sizeof(rejb), &rl, &st) == CMP_RES_REWRITE);
  nn2 = st.outBytes;
  CHECK(n1 == nn2 && !memcmp(o1, o2, n1));
  CHECK(!has(o1, n1, "20261103-upper_a") && has(o1, n1, "\"effort_rpe\":6"));

  // ---- stress: append / delete / compaction threads, each whole operation under one mutex ----
  static struct Shared sh;
  pthread_mutex_init(&sh.mu, NULL);
  const char *v = "{\"t\":\"session\",\"id\":\"victim\",\"date\":\"2026-11-01\"}\n";
  memcpy(sh.file, v, strlen(v)); sh.n = (uint32_t)strlen(v);
  pthread_t ta, td, tc;
  pthread_create(&ta, NULL, appender, &sh); pthread_create(&td, NULL, deleter, &sh); pthread_create(&tc, NULL, compactor, &sh);
  pthread_join(ta, NULL); pthread_join(td, NULL); pthread_join(tc, NULL);
  deleteOnce(&sh);              // a victim line appended after the last delete pass
  uint32_t lines = 0; for (uint32_t i = 0; i < sh.n; i++) lines += sh.file[i] == '\n';
  CHECK(sh.appended == 400 && lines == 300 && !has(sh.file, sh.n, "victim"));   // no append lost, nothing torn
  CHECK(sh.n > 0 && sh.file[sh.n - 1] == '\n');

  // ---- cardio attached to a workout: cardio id == session id (current main csave(): id YYYYMMDD-<session>[x]) ----
  CmpWorkoutDel wd = { "20261214-upper_a", 0, 1 };
  const char *wk = REAL14 "\n"
    "{\"t\":\"cardio\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\",\"session\":\"upper_a\",\"mode\":\"zone2_walk\",\"duration_min\":15}\n"
    "{\"t\":\"cardio\",\"id\":\"20261214-upper_ax\",\"date\":\"2026-12-14\",\"session\":\"upper_a\",\"mode\":\"zone2_walk\",\"duration_min\":20}\n"
    "{\"t\":\"cardio\",\"id\":\"20261214-cardio_a\",\"date\":\"2026-12-14\",\"session\":\"cardio_a\",\"mode\":\"intervals\",\"duration_min\":30}\n"
    "{\"t\":\"body\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\",\"weight_kg\":72}\n"
    "{\"t\":\"session\",\"id\":\"20261214-upper_ax\",\"date\":\"2026-12-14\",\"notes\":\"\\\"id\\\":\\\"20261214-upper_a\\\"\"}\n"
    REAL15 "\n";
  CHECK(filt(wk, outb, &n, cmpDropWorkout, &wd) == 2 && wd.primary == 1);   // session + attached cardio only
  const char *wkeep = "{\"t\":\"cardio\",\"id\":\"20261214-upper_ax\",\"date\":\"2026-12-14\",\"session\":\"upper_a\",\"mode\":\"zone2_walk\",\"duration_min\":20}\n"
    "{\"t\":\"cardio\",\"id\":\"20261214-cardio_a\",\"date\":\"2026-12-14\",\"session\":\"cardio_a\",\"mode\":\"intervals\",\"duration_min\":30}\n"
    "{\"t\":\"body\",\"id\":\"20261214-upper_a\",\"date\":\"2026-12-14\",\"weight_kg\":72}\n"
    "{\"t\":\"session\",\"id\":\"20261214-upper_ax\",\"date\":\"2026-12-14\",\"notes\":\"\\\"id\\\":\\\"20261214-upper_a\\\"\"}\n"
    REAL15 "\n";
  CHECK(n == strlen(wkeep) && !memcmp(outb, wkeep, n));   // standalone cardio on the same day: byte-intact
  // unknown session: primary 0 even when cardio with that id exists (the store then writes nothing)
  CmpWorkoutDel unk = { "20261215-upper_a", 0, 1 };
  CHECK(filt("{\"t\":\"cardio\",\"id\":\"20261215-upper_a\",\"date\":\"2026-12-15\"}\n", outb, &n, cmpDropWorkout, &unk) == 1 && unk.primary == 0);
  // cross-month: session saved 1 Jan, its cardio logged 31 Dec -> each file filtered with the same rule
  CmpWorkoutDel nyw = { "20261231-upper_push", 0, 1 };
  CHECK(filt("{\"t\":\"cardio\",\"id\":\"20261231-upper_push\",\"date\":\"2026-12-31\",\"session\":\"upper_push\"}\n" REAL15 "\n", outb, &n, cmpDropWorkout, &nyw) == 1
        && nyw.primary == 0 && n == strlen(REAL15) + 1 && !memcmp(outb, REAL15 "\n", n));
  CHECK(filt("{\"t\":\"session\",\"id\":\"20261231-upper_push\",\"date\":\"2027-01-01\"}\n", outb, &n, cmpDropWorkout, &nyw) == 1 && nyw.primary == 1 && n == 0);
  // t=cardio on its own: only that cardio entry
  CmpKeyMatch kc = { "cardio", "20261214-upper_a" };
  CHECK(filt(wk, outb, &n, cmpDropKey, &kc) == 1 && has(outb, n, "\"t\":\"session\",\"id\":\"20261214-upper_a\""));

  testDeleteOrder();

  if (fails) { printf("%d failure(s)\n", fails); return 1; }
  printf("history delete core: all checks passed\n");
  return 0;
}
