// Slice 6 host harness: compacts one NDJSON file with buddy_compact_core.h.
// stdout = compacted bytes (only when rewritten); stderr = one JSON stats line. Used by the pytest fuzz.
#include <stdio.h>
#include "../../xiao/buddy_workout/buddy_compact_core.h"

static char inb[CMP_MAX_FILE + 1], outb[CMP_MAX_FILE + 1], lineb[CMP_MAX_LINE], rejb[CMP_REJ_CAP];
static CmpEntry idx[CMP_MAX_LINES];

int main(int argc, char **argv) {
  if (argc < 2) return 2;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return 2;
  size_t n = fread(inb, 1, sizeof(inb), f);
  fclose(f);
  CmpStats st; uint32_t rl = 0;
  int r = cmpCompactBuf(inb, (uint32_t)n, outb, sizeof(outb), lineb, idx, CMP_MAX_LINES, rejb, sizeof(rejb), &rl, &st);
  if (r == CMP_RES_REWRITE) fwrite(outb, 1, st.outBytes, stdout);
  fprintf(stderr, "{\"res\":%d,\"lines\":%u,\"blanks\":%u,\"survivors\":%u,\"rejects\":%u,\"out\":%u,\"skip\":%d,\"rej_bytes\":%u}\n",
          r, st.lines, st.blanks, st.survivors, st.rejects, st.outBytes, st.skip, rl);
  return 0;
}
