// Host-side build of xiao/jelly_eyes/jelly_core.h. Reads test cases on stdin, writes raw RGB565 frames.
// Line format: mood1 mood2 u t gx gy sx sy bounceL bounceR blink
//   (mood2/u = blend between two moods like a mood-change blink; u=0 means plain mood1)
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "../../../../xiao/jelly_eyes/jelly_core.h"

static int moodId(const char *n) {
  for (int i = 0; i < MOOD_COUNT; i++) if (!strcmp(n, MOOD_NAMES[i])) return i;
  fprintf(stderr, "bad mood %s\n", n); exit(2);
}
// The sketch colours come from tft.color565(50,230,255)
static uint16_t c565(int r, int g, int b) { return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3); }

int main(int argc, char **argv) {
  const char *out = argc > 1 ? argv[1] : "frames.bin";
  fb = (uint16_t *)malloc(SCR_W * SCR_H * 2);
  C_BG = c565(0, 0, 0); C_EYE = c565(50, 230, 255);
  coreInit();
  FILE *f = fopen(out, "wb");
  char m1[32], m2[32]; float u, t, gx, gy, sx, sy, bl, br, blink;
  while (scanf("%31s %31s %f %f %f %f %f %f %f %f %f", m1, m2, &u, &t, &gx, &gy, &sx, &sy, &bl, &br, &blink) == 11) {
    for (int i = 0; i < SCR_W * SCR_H; i++) fb[i] = C_BG;
    Params p = lerpParams(moodParams(moodId(m1)), moodParams(moodId(m2)), smooth01(u));
    Box boxes[2];
    renderBlobs(p, t, gx, gy, sx, sy, bl, br, blink, boxes);
    fwrite(fb, 2, SCR_W * SCR_H, f);
    // dirty boxes must contain every non-background pixel
    for (int y = 0; y < SCR_H; y++) for (int x = 0; x < SCR_W; x++) if (fb[y * SCR_W + x] != C_BG) {
      bool in = false;
      for (int s = 0; s < 2; s++) in |= (x >= boxes[s].x0 && x <= boxes[s].x1 && y >= boxes[s].y0 && y <= boxes[s].y1);
      if (!in) { fprintf(stderr, "pixel outside dirty box at %d,%d (%s)\n", x, y, m1); return 3; }
    }
  }
  fclose(f);
  return 0;
}
