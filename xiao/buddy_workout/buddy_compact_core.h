#pragma once
// Slice 6: monthly NDJSON log compaction, pure logic (Sage phase2/compaction.md §2-§4).
// No Arduino / LittleFS / FreeRTOS here: host-compiled and fuzzed by tests/host/compact_*.c + pytest.
//
// Per closed month file: keep the LAST line per record key (t ":" id, the key rebuildLogs() uses),
// keep tombstones, sort survivors by record date (then original order), quarantine lines the SPA
// could not parse. Lines are validated with a small recursive-descent JSON checker (no allocation,
// depth <= 16) so user text such as notes containing "t":"session" can never be mistaken for a key.
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>

#define CMP_MAX_LINE 8192u            // MAX_LOG_LINE_BYTES
#define CMP_MAX_LINES 4096u           // index cap (98 KB PSRAM); more lines => skip, never truncate
#define CMP_MAX_FILE (512u * 1024u)   // larger month files are skipped
#define CMP_REJ_CAP 4096u             // quarantine (.rej) bytes kept for forensics
#define CMP_MAX_DEPTH 16             // recursion bound: keeps the 6 KB compact task stack safe

typedef struct { uint64_t key; uint32_t off; uint16_t len; uint32_t date; } CmpEntry;

// ---- line validation / field extraction ----
typedef struct { const char *s; size_t n, i; int depth; } CmpP;
typedef struct { size_t tb, te, ib, ie, db, de, sb, se; int hasT, hasId, hasDate, del, esc, hasSrc; } CmpInfo;

static inline void cmpWs(CmpP *p) {   // JSON whitespace; '\r' allowed (the SPA trims it, see notes)
  while (p->i < p->n && (p->s[p->i] == ' ' || p->s[p->i] == '\t' || p->s[p->i] == '\r')) p->i++;
}
static inline int cmpHex(char c) { return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'); }
// String: on success *b..*e is the raw content between the quotes; *esc set if it had an escape.
static inline int cmpStr(CmpP *p, size_t *b, size_t *e, int *esc) {
  if (p->i >= p->n || p->s[p->i] != '"') return 0;
  p->i++;
  *b = p->i; *esc = 0;
  while (p->i < p->n) {
    unsigned char c = (unsigned char)p->s[p->i];
    if (c == '"') { *e = p->i; p->i++; return 1; }
    if (c < 0x20) return 0;
    if (c == '\\') {
      *esc = 1;
      if (p->i + 1 >= p->n) return 0;
      char x = p->s[p->i + 1];
      if (x == 'u') {
        if (p->i + 5 >= p->n || !cmpHex(p->s[p->i + 2]) || !cmpHex(p->s[p->i + 3]) || !cmpHex(p->s[p->i + 4]) || !cmpHex(p->s[p->i + 5])) return 0;
        p->i += 6; continue;
      }
      if (!strchr("\"\\/bfnrt", x) || x == 0) return 0;
      p->i += 2; continue;
    }
    p->i++;
  }
  return 0;
}
static inline int cmpDigits(CmpP *p) { size_t s0 = p->i; while (p->i < p->n && p->s[p->i] >= '0' && p->s[p->i] <= '9') p->i++; return p->i > s0; }
static inline int cmpLit(CmpP *p, int *isTrue) {
  const char *s = p->s + p->i; size_t r = p->n - p->i;
  *isTrue = 0;
  if (r >= 4 && !memcmp(s, "true", 4)) { p->i += 4; *isTrue = 1; return 1; }
  if (r >= 5 && !memcmp(s, "false", 5)) { p->i += 5; return 1; }
  if (r >= 4 && !memcmp(s, "null", 4)) { p->i += 4; return 1; }
  if (p->s[p->i] == '-') p->i++;
  if (p->i < p->n && p->s[p->i] == '0') p->i++;
  else if (!cmpDigits(p)) return 0;
  if (p->i < p->n && p->s[p->i] == '.') { p->i++; if (!cmpDigits(p)) return 0; }
  if (p->i < p->n && (p->s[p->i] == 'e' || p->s[p->i] == 'E')) {
    p->i++;
    if (p->i < p->n && (p->s[p->i] == '+' || p->s[p->i] == '-')) p->i++;
    if (!cmpDigits(p)) return 0;
  }
  return 1;
}
static inline int cmpObj(CmpP *p, CmpInfo *o);
static inline int cmpArr(CmpP *p);
static inline int cmpVal(CmpP *p, size_t *sb, size_t *se, int *isStr, int *isTrue, int *esc) {
  *isStr = 0; *isTrue = 0; *esc = 0;
  if (p->i >= p->n) return 0;
  char c = p->s[p->i];
  if (c == '"') { *isStr = 1; return cmpStr(p, sb, se, esc); }
  if (c == '{') return cmpObj(p, NULL);
  if (c == '[') return cmpArr(p);
  return cmpLit(p, isTrue);
}
static inline int cmpArr(CmpP *p) {
  if (++p->depth > CMP_MAX_DEPTH) return 0;
  p->i++; cmpWs(p);
  if (p->i < p->n && p->s[p->i] == ']') { p->i++; p->depth--; return 1; }
  for (;;) {
    size_t b, e; int s, t, x;
    cmpWs(p);
    if (!cmpVal(p, &b, &e, &s, &t, &x)) return 0;
    cmpWs(p);
    if (p->i >= p->n) return 0;
    if (p->s[p->i] == ',') { p->i++; continue; }
    if (p->s[p->i] == ']') { p->i++; p->depth--; return 1; }
    return 0;
  }
}
static inline int cmpKeyIs(const CmpP *p, size_t b, size_t e, const char *k) {
  size_t L = strlen(k);
  return e - b == L && !memcmp(p->s + b, k, L);
}
// o != NULL only for the top-level object: record depth-1 t / id / date / deleted (last one wins, as JSON.parse).
static inline int cmpObj(CmpP *p, CmpInfo *o) {
  if (++p->depth > CMP_MAX_DEPTH) return 0;
  p->i++; cmpWs(p);
  if (p->i < p->n && p->s[p->i] == '}') { p->i++; p->depth--; return 1; }
  for (;;) {
    size_t kb, ke, vb = 0, ve = 0; int kesc, isStr, isTrue, vesc;
    cmpWs(p);
    if (!cmpStr(p, &kb, &ke, &kesc)) return 0;
    cmpWs(p);
    if (p->i >= p->n || p->s[p->i] != ':') return 0;
    p->i++; cmpWs(p);
    if (!cmpVal(p, &vb, &ve, &isStr, &isTrue, &vesc)) return 0;
    if (o && !kesc) {
      if (cmpKeyIs(p, kb, ke, "t")) { o->hasT = isStr; o->tb = vb; o->te = ve; if (isStr && vesc) o->esc = 1; }
      else if (cmpKeyIs(p, kb, ke, "id")) { o->hasId = isStr; o->ib = vb; o->ie = ve; if (isStr && vesc) o->esc = 1; }
      else if (cmpKeyIs(p, kb, ke, "date")) { o->hasDate = isStr && !vesc; o->db = vb; o->de = ve; }
      else if (cmpKeyIs(p, kb, ke, "deleted")) { o->del = isTrue; }
      else if (cmpKeyIs(p, kb, ke, "src")) { o->hasSrc = isStr && !vesc; o->sb = vb; o->se = ve; }   // seed marker (history delete)
    } else if (o && kesc) {
      o->esc = 1;   // an escaped key could spell "t"/"id": too ambiguous to judge, skip the file
    }
    cmpWs(p);
    if (p->i >= p->n) return 0;
    if (p->s[p->i] == ',') { p->i++; continue; }
    if (p->s[p->i] == '}') { p->i++; p->depth--; return 1; }
    return 0;
  }
}

static inline uint64_t cmpFnv(uint64_t h, const char *s, size_t n) {
  for (size_t i = 0; i < n; i++) { h ^= (unsigned char)s[i]; h *= 0x100000001b3ULL; }
  return h;
}

enum { CMP_LINE_OK = 0, CMP_LINE_REJECT = 1, CMP_LINE_ESCAPED = 2 };
// One NDJSON line (without '\n'). OK => *key, *date (YYYYMMDD or 0), *del filled.
static inline int cmpScanLine(const char *s, size_t n, uint64_t *key, uint32_t *date, int *del) {
  if (n == 0 || n > CMP_MAX_LINE) return CMP_LINE_REJECT;
  CmpP p = { s, n, 0, 0 };
  CmpInfo o; memset(&o, 0, sizeof(o));
  cmpWs(&p);
  if (p.i >= n || s[p.i] != '{') return CMP_LINE_REJECT;
  if (!cmpObj(&p, &o)) return CMP_LINE_REJECT;
  cmpWs(&p);
  if (p.i != n) return CMP_LINE_REJECT;
  if (o.esc) return CMP_LINE_ESCAPED;
  if (!o.hasT || !o.hasId) return CMP_LINE_REJECT;
  uint64_t h = 0xcbf29ce484222325ULL;
  h = cmpFnv(h, s + o.tb, o.te - o.tb);
  h = cmpFnv(h, ":", 1);
  h = cmpFnv(h, s + o.ib, o.ie - o.ib);
  *key = h;
  *date = 0;
  if (o.hasDate && o.de - o.db == 10) {
    const char *d = s + o.db; int ok = d[4] == '-' && d[7] == '-';
    for (int i = 0; i < 10 && ok; i++) if (i != 4 && i != 7 && (d[i] < '0' || d[i] > '9')) ok = 0;
    if (ok) *date = (uint32_t)(atoi(d) * 10000 + atoi(d + 5) * 100 + atoi(d + 8));
  }
  *del = o.del;
  return CMP_LINE_OK;
}

// ---- pass 1: streaming line splitter + index ----
typedef struct {
  CmpEntry *idx; uint32_t n, cap;
  uint32_t lines, rejects, blanks, cr, noNl;
  int skip;                       // 0, CMP_SKIP_TOO_MANY or CMP_SKIP_ESCAPED
  char *rej; uint32_t rejLen, rejCap;
  char *buf; uint32_t len; uint32_t start, pos; int over;   // splitter (buf >= CMP_MAX_LINE)
} CmpPass1;
enum { CMP_SKIP_NONE = 0, CMP_SKIP_TOO_MANY = 1, CMP_SKIP_ESCAPED = 2 };

static inline void cmpReject(CmpPass1 *s, const char *l, size_t n) {
  s->rejects++;
  if (!s->rej) return;
  size_t room = s->rejCap > s->rejLen ? s->rejCap - s->rejLen : 0;
  if (n + 1 > room) return;     // N7: whole lines only; a line that does not fit is dropped, never cut
  memcpy(s->rej + s->rejLen, l, n); s->rejLen += (uint32_t)n;
  s->rej[s->rejLen++] = '\n';
}
static inline void cmpLine(CmpPass1 *s, const char *l, size_t n, uint32_t off, int bad) {
  if (!bad) while (n && l[n - 1] == '\r') { n--; s->cr++; }   // CRLF: trim trailing \r, written back with LF (Sage)
  if (!bad && n == 0) { s->blanks++; return; }   // blank: dropped (the SPA skips it too)
  s->lines++;
  uint64_t key; uint32_t date; int del;
  int r = bad ? CMP_LINE_REJECT : cmpScanLine(l, n, &key, &date, &del);
  if (r == CMP_LINE_ESCAPED) { s->skip = CMP_SKIP_ESCAPED; return; }
  if (r != CMP_LINE_OK) { cmpReject(s, l, n); return; }
  if (s->n >= s->cap) { s->skip = CMP_SKIP_TOO_MANY; return; }
  CmpEntry *e = &s->idx[s->n++];
  e->key = key; e->off = off; e->len = (uint16_t)n; e->date = date;
  (void)del;   // tombstones are ordinary records: their last line is kept
}
static inline void cmpFeed(CmpPass1 *s, const char *c, size_t n) {
  for (size_t i = 0; i < n; i++, s->pos++) {
    if (c[i] == '\n') { cmpLine(s, s->buf, s->len, s->start, s->over); s->len = 0; s->over = 0; s->start = s->pos + 1; }
    else if (s->len < CMP_MAX_LINE) s->buf[s->len++] = c[i];
    else s->over = 1;              // > 8 KB: rejected once the line ends
  }
}
static inline void cmpFeedEnd(CmpPass1 *s) {
  // Hale PR #6 M1: a last line without '\n' is NOT always torn: a month restored from a backup ends in a
  // complete record with no '\n' (monthLogs() joined with '\n'). Validate it like any other line; only a
  // tail that fails validation (power cut mid-append, glued records) is torn and rejected.
  if (s->len || s->over) {
    uint64_t k; uint32_t d; int del;
    int ok = !s->over && s->len && cmpScanLine(s->buf, s->len, &k, &d, &del) != CMP_LINE_REJECT;
    if (ok) s->noNl = 1;          // kept; the rewrite adds the missing '\n'
    cmpLine(s, s->buf, s->len, s->start, !ok);
  }
  s->len = 0;
}

// N7: bytes of rej[0..len) that fit in room without cutting a line (rej is whole '\n'-terminated lines).
static inline uint32_t cmpRejFit(const char *rej, uint32_t len, uint32_t room) {
  if (len <= room) return len;
  uint32_t k = room;
  while (k > 0 && rej[k - 1] != '\n') k--;
  return k;
}

// ---- select survivors ----
static inline int cmpByKey(const void *a, const void *b) {
  const CmpEntry *x = (const CmpEntry *)a, *y = (const CmpEntry *)b;
  if (x->key != y->key) return x->key < y->key ? -1 : 1;
  return x->off < y->off ? -1 : x->off > y->off ? 1 : 0;
}
static inline int cmpByDate(const void *a, const void *b) {
  const CmpEntry *x = (const CmpEntry *)a, *y = (const CmpEntry *)b;
  if (x->date != y->date) return x->date < y->date ? -1 : 1;   // date-less (0) first
  return x->off < y->off ? -1 : x->off > y->off ? 1 : 0;
}
// Keeps the last line of each key, ordered by (date, offset). Returns the survivor count.
static inline uint32_t cmpSelect(CmpEntry *e, uint32_t n) {
  if (!n) return 0;
  qsort(e, n, sizeof(CmpEntry), cmpByKey);
  uint32_t m = 0;
  for (uint32_t i = 0; i < n; i++) if (i + 1 == n || e[i + 1].key != e[i].key) e[m++] = e[i];
  qsort(e, m, sizeof(CmpEntry), cmpByDate);
  return m;
}
static inline int cmpInOrder(const CmpEntry *e, uint32_t m) {
  for (uint32_t i = 1; i < m; i++) if (e[i].off <= e[i - 1].off) return 0;
  return 1;
}
static inline uint32_t cmpOutBytes(const CmpEntry *e, uint32_t m) { uint32_t b = 0; for (uint32_t i = 0; i < m; i++) b += e[i].len + 1u; return b; }
// Rewrite only when it changes something worth a flash write (§2.3).
static inline int cmpShouldRewrite(uint32_t lines, uint32_t blanks, uint32_t cr, uint32_t noNl, uint32_t m, int inOrder, uint32_t rejects, uint32_t oldBytes, uint32_t newBytes) {
  if (m == lines && inOrder && rejects == 0 && blanks == 0 && cr == 0 && noNl == 0) return 0;
  if (cr || noNl) return 1;   // CRLF / missing final '\n' are normalised   // CRLF lines are normalised to LF whenever the month is compacted
  if (rejects) return 1;
  uint32_t saved = oldBytes > newBytes ? oldBytes - newBytes : 0;
  if (saved < 512u && (uint64_t)saved * 20u < oldBytes) return 0;
  return 1;
}

// ---- eligibility and trigger (§2.1, §3) ----
// Closed = month < current month and today >= the 2nd of the following month (late back-fills).
static inline int cmpMonthClosed(int y, int m, int32_t todayYmd) {
  if (todayYmd <= 0 || m < 1 || m > 12) return 0;
  int ny = m == 12 ? y + 1 : y, nm = m == 12 ? 1 : m + 1;
  return todayYmd >= (int32_t)(ny * 10000 + nm * 100 + 2);
}
// marker = size after the last done/no-op check; skipped = size when the month was skipped for an
// escaped t/id (0 = never). Either matching the current size means "already handled"; a size change
// (append, import) makes the month eligible again.
static inline int cmpEligible(int closed, int timeOk, uint32_t size, uint32_t marker, uint32_t skipped, uint32_t freeBytes) {
  if (!timeOk || !closed || size == 0 || size == marker || size == skipped || size > CMP_MAX_FILE) return 0;
  uint32_t head = size / 4 > 16384u ? size / 4 : 16384u;
  return freeBytes >= size + head;
}
typedef struct {
  int voice, softap, overlay, reactPending, compacting, timeOk, gaveUp;
  uint32_t msSinceWake, msSinceHttp, largestInternal;
  int localMinutes;   // minutes since local midnight (AEST)
} CmpTrigger;
static inline int cmpTriggerOk(const CmpTrigger *t) {
  if (t->voice || t->softap || t->overlay || t->reactPending || t->compacting || !t->timeOk || t->gaveUp) return 0;
  if (t->msSinceWake < 60000u || t->msSinceHttp < 30000u) return 0;
  if (t->largestInternal < 32768u) return 0;
  int night = t->localMinutes >= 60 && t->localMinutes < 300;                   // 01:00-05:00
  int idle = t->msSinceWake >= 600000u && t->msSinceHttp >= 600000u;            // >= 10 min fully idle
  return night || idle;
}
// Abort between write chunks (§3): wake / listening / any HTTP request / Wi-Fi setup.
static inline int cmpShouldAbort(int voice, int softap, uint32_t httpStampAtStart, uint32_t httpStampNow, uint32_t wakeStampAtStart, uint32_t wakeStampNow) {
  return voice || softap || httpStampNow != httpStampAtStart || wakeStampNow != wakeStampAtStart;
}

// ---- whole-buffer compaction (host tests + fuzz; the firmware streams the same steps from LittleFS) ----
enum { CMP_RES_NOOP = 0, CMP_RES_REWRITE = 1, CMP_RES_SKIP = 2 };
typedef struct { uint32_t lines, blanks, survivors, rejects, outBytes; int skip; } CmpStats;
static inline int cmpCompactBuf(const char *in, uint32_t n, char *out, uint32_t outCap, char *lineBuf,
                         CmpEntry *idx, uint32_t idxCap, char *rej, uint32_t rejCap, uint32_t *rejLen, CmpStats *st) {
  CmpPass1 s; memset(&s, 0, sizeof(s));
  s.idx = idx; s.cap = idxCap; s.rej = rej; s.rejCap = rejCap; s.buf = lineBuf;
  memset(st, 0, sizeof(*st));
  if (n > CMP_MAX_FILE) { st->skip = CMP_SKIP_TOO_MANY; return CMP_RES_SKIP; }
  cmpFeed(&s, in, n); cmpFeedEnd(&s);
  if (rejLen) *rejLen = s.rejLen;
  st->lines = s.lines; st->blanks = s.blanks; st->rejects = s.rejects; st->skip = s.skip;
  if (s.skip) return CMP_RES_SKIP;
  uint32_t m = cmpSelect(idx, s.n);
  int inOrder = cmpInOrder(idx, m);
  uint32_t ob = cmpOutBytes(idx, m);
  st->survivors = m; st->outBytes = ob;
  if (!cmpShouldRewrite(s.lines, s.blanks, s.cr, s.noNl, m, inOrder, s.rejects, n, ob)) return CMP_RES_NOOP;
  if (ob > outCap) { st->skip = CMP_SKIP_TOO_MANY; return CMP_RES_SKIP; }
  uint32_t k = 0;
  for (uint32_t i = 0; i < m; i++) { memcpy(out + k, in + idx[i].off, idx[i].len); k += idx[i].len; out[k++] = '\n'; }
  return CMP_RES_REWRITE;
}

// ---- History delete + seed cleanup (Cody, feat/history-delete) ----
// Both rewrite a month file by dropping whole lines; every other line is copied byte-for-byte.
// Matching only looks at TOP-LEVEL string fields of a line that validates as one JSON object, so
// user text (notes) or nested objects that happen to contain "src":"baseline" can never match.

// Top-level fields of one line. 1 = valid single object without escaped keys / t / id, else 0.
static inline int cmpTopFields(const char *s, size_t n, CmpInfo *o) {
  memset(o, 0, sizeof(*o));
  if (n == 0 || n > CMP_MAX_LINE) return 0;
  CmpP p = { s, n, 0, 0 };
  cmpWs(&p);
  if (p.i >= n || s[p.i] != '{' || !cmpObj(&p, o)) return 0;
  cmpWs(&p);
  return p.i == n && !o->esc;
}
static inline int cmpFieldIs(const char *s, size_t b, size_t e, const char *v) {
  size_t L = strlen(v);
  return e - b == L && !memcmp(s + b, v, L);
}

// The record a History row stands for: one (t, id) pair, the same key rebuildLogs() and compaction use.
typedef struct { const char *t; const char *id; } CmpKeyMatch;
static inline int cmpDropKey(const char *s, size_t n, void *ctx) {
  const CmpKeyMatch *k = (const CmpKeyMatch *)ctx;
  CmpInfo o;
  if (!cmpTopFields(s, n, &o) || !o.hasT || !o.hasId) return 0;
  return cmpFieldIs(s, o.tb, o.te, k->t) && cmpFieldIs(s, o.ib, o.ie, k->id);
}
// Cardio attached to a workout (Reports update, Delivery Lead decision): current main writes a cardio line
// {t:"cardio", id:<YYYYMMDD-session>[x], date, session, ...}; its "id" is the workout's session id (the same
// YYYYMMDD-<session> the strength session gets), with "x" appended when it was logged for another weekday.
// So a cardio entry belongs to a strength session when its id equals the session id exactly. There is no
// other link field. Deleting t=session drops the session's lines AND the cardio lines with the same id,
// in the same locked pass; t=cardio deletes only that cardio entry.
typedef struct { const char *id; uint32_t primary; int tally; } CmpWorkoutDel;   // tally: count session lines (pass 1 only)
static inline int cmpDropWorkout(const char *s, size_t n, void *ctx) {
  CmpWorkoutDel *k = (CmpWorkoutDel *)ctx;
  CmpInfo o;
  if (!cmpTopFields(s, n, &o) || !o.hasT || !o.hasId) return 0;
  if (!cmpFieldIs(s, o.ib, o.ie, k->id)) return 0;
  if (cmpFieldIs(s, o.tb, o.te, "session")) { if (k->tally) k->primary++; return 1; }
  return cmpFieldIs(s, o.tb, o.te, "cardio");
}

// Orchestration of a workout delete over N month files, pure so the host test drives the exact logic the store runs.
// op(idx, write, k, ctx): write=0 counts what cmpDropWorkout would drop in month idx (nothing written), write=1 rewrites it.
// Returns lines dropped, or -1 on error. Pass 1 counts the session's own lines per month; with none, nothing is
// written (unknown id -> 404, attached cardio never goes without its workout). Pass 2 (N7) rewrites the months that hold
// NO session line first (e.g. a January cardio) and the months holding the session's lines LAST, and stops at the first
// error. A power cut or failure part-way therefore leaves the session in place, so a retry still finds it, instead of an
// orphan cardio whose session is gone (which would answer 404 forever). Returns total lines removed.
#define CMP_MAX_MONTHS 240
typedef int (*CmpMonthOp)(int idx, int write, CmpWorkoutDel *k, void *ctx);
static inline int cmpDeleteWorkoutRun(int nm, CmpMonthOp op, void *ctx, const char *id, int *primary, int *monthsTouched, int *err) {
  CmpWorkoutDel k = { id, 0, 1 };
  unsigned char hasSession[CMP_MAX_MONTHS];
  int removed = 0;
  *primary = 0; *monthsTouched = 0; *err = 0;
  if (nm > CMP_MAX_MONTHS) nm = CMP_MAX_MONTHS;
  for (int i = 0; i < nm; i++) {                  // pass 1: count only
    uint32_t before = k.primary;
    if (op(i, 0, &k, ctx) < 0) { *err = 1; return 0; }
    hasSession[i] = k.primary != before;
  }
  if (k.primary == 0) return 0;                   // unknown session: nothing written
  k.tally = 0;
  for (int last = 0; last < 2; last++)            // pass 2: months without a session line, then the session's months
    for (int i = 0; i < nm; i++) {
      if ((hasSession[i] ? 1 : 0) != last) continue;
      int r = op(i, 1, &k, ctx);
      if (r < 0) { *err = 1; return 0; }
      if (r > 0) { removed += r; (*monthsTouched)++; }
    }
  *primary = (int)k.primary;
  return removed;
}

// DELETE /api/log arguments: a workout row (strength session or cardio entry) and a plain SPA id.
static inline int cmpDeleteArgsOk(const char *t, const char *id) {
  if (!t || !id || (strcmp(t, "session") != 0 && strcmp(t, "cardio") != 0)) return 0;
  size_t n = strlen(id);
  if (n == 0 || n > 40) return 0;
  for (size_t i = 0; i < n; i++) {
    char c = id[i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_' || c == '-')) return 0;
  }
  return 1;
}

// Old seeded baseline (13 Dec 2026 import, removed from the SPA): identified ONLY by its explicit
// markers, never by date. Both seed records carry top-level "src":"baseline"; the seed session also has
// the fixed id "20261213-baseline". The current firmware never writes "src" and its session ids are
// YYYYMMDD-<plan session> (upper_a, lower_a, ...), so a real workout can never match.
#define CMP_SEED_SESSION_ID "20261213-baseline"
static inline int cmpIsSeedLine(const char *s, size_t n, void *ctx) {
  (void)ctx;
  CmpInfo o;
  if (!cmpTopFields(s, n, &o)) return 0;
  if (o.hasSrc && cmpFieldIs(s, o.sb, o.se, "baseline")) return 1;
  return o.hasT && o.hasId && cmpFieldIs(s, o.tb, o.te, "session") && cmpFieldIs(s, o.ib, o.ie, CMP_SEED_SESSION_ID);
}

// Streaming line filter. Kept lines go to emit() unchanged (a missing final '\n' is added); blank and
// unparsable lines are kept too (they are not ours to drop). A line over 8 KB cannot be copied verbatim
// through the line buffer, so it sets err and the caller leaves the file untouched.
typedef int (*CmpDropFn)(const char *l, size_t n, void *ctx);
typedef int (*CmpEmitFn)(const char *l, size_t n, void *ctx);   // write l[0..n) + '\n'; 0 = failed
typedef struct {
  CmpDropFn drop; void *dctx;
  CmpEmitFn emit; void *ectx;                  // emit NULL = count only (pass 1)
  char *buf; uint32_t len; int over;           // buf >= CMP_MAX_LINE bytes
  uint32_t kept, dropped, outBytes; int err;
} CmpFilter;
static inline void cmpFilterLine(CmpFilter *f) {
  if (f->err) return;
  if (f->over) { f->err = 1; return; }
  if (f->len && f->drop(f->buf, f->len, f->dctx)) { f->dropped++; return; }
  if (f->emit && !f->emit(f->buf, f->len, f->ectx)) { f->err = 1; return; }
  f->kept++;
  f->outBytes += f->len + 1u;
}
static inline void cmpFilterFeed(CmpFilter *f, const char *c, size_t n) {
  for (size_t i = 0; i < n && !f->err; i++) {
    if (c[i] == '\n') { cmpFilterLine(f); f->len = 0; f->over = 0; }
    else if (f->len < CMP_MAX_LINE) f->buf[f->len++] = c[i];
    else f->over = 1;
  }
}
static inline void cmpFilterEnd(CmpFilter *f) {
  if (f->len || f->over) cmpFilterLine(f);
  f->len = 0; f->over = 0;
}

// Whole-buffer version for the host tests (the firmware streams the same filter from LittleFS).
typedef struct { char *out; uint32_t cap, n; } CmpBufOut;
static inline int cmpBufEmit(const char *l, size_t n, void *ctx) {
  CmpBufOut *b = (CmpBufOut *)ctx;
  if (b->n + n + 1 > b->cap) return 0;
  memcpy(b->out + b->n, l, n); b->n += (uint32_t)n;
  b->out[b->n++] = '\n';
  return 1;
}
// Returns lines dropped (out filled with the kept lines), or -1 on error (output must be ignored).
static inline int cmpFilterBuf(const char *in, uint32_t n, char *out, uint32_t cap, uint32_t *outLen,
                               char *lineBuf, CmpDropFn drop, void *ctx) {
  CmpBufOut b = { out, cap, 0 };
  CmpFilter f; memset(&f, 0, sizeof(f));
  f.drop = drop; f.dctx = ctx; f.emit = cmpBufEmit; f.ectx = &b; f.buf = lineBuf;
  cmpFilterFeed(&f, in, n); cmpFilterEnd(&f);
  *outLen = b.n;
  return f.err ? -1 : (int)f.dropped;
}
