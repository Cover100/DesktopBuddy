// Jelly-blob render core for jelly_eyes.ino: plain C++ with no Arduino calls, so the same file is
// compiled on a PC by designs/eye-concepts/src/jelly_host_test to verify it against the Python renders.
// Contains: anti-aliased polygon fill, blob outline formula, per-eye drawing, dirty-box helpers.
#pragma once
#include <math.h>
#include <stdint.h>
#include <string.h>

#define SCR_W 320
#define SCR_H 240
#define OUTLINE_N 96
#define ELLIPSE_N 48
#define TAU_F 6.28318530717958647692f

static uint16_t *fb = nullptr;       // SCR_W*SCR_H RGB565 frame buffer (native endianness)
static uint16_t C_EYE = 0, C_BG = 0, C_EYE_HI = 0, C_EYE_GLOW = 0, C_EYE_DIM = 0; // Theme A RGB565, set in setup()
static float gWobbleScale = 1.0f, gWobbleSpeed = 1.0f;

struct Pt { float x, y; };
struct Box { int x0, y0, x1, y1; };  // inclusive; empty when x1 < x0
static inline Box boxEmpty() { Box b = {SCR_W, SCR_H, -1, -1}; return b; }
static inline bool boxIsEmpty(const Box &b) { return b.x1 < b.x0 || b.y1 < b.y0; }
static inline Box boxUnion(const Box &a, const Box &b) {
  if (boxIsEmpty(a)) return b;
  if (boxIsEmpty(b)) return a;
  Box r = { a.x0 < b.x0 ? a.x0 : b.x0, a.y0 < b.y0 ? a.y0 : b.y0,
            a.x1 > b.x1 ? a.x1 : b.x1, a.y1 > b.y1 ? a.y1 : b.y1 };
  return r;
}
static inline bool boxTouch(const Box &a, const Box &b) {
  if (boxIsEmpty(a) || boxIsEmpty(b)) return false;
  return !(a.x1 + 1 < b.x0 || b.x1 + 1 < a.x0 || a.y1 + 1 < b.y0 || b.y1 + 1 < a.y0);
}
static Box gBox;                     // bounds of everything drawn since last reset

// Blob parameters (same names as jelly.py), plus 2 animation weights.
struct Params {
  float w, h;        // half-size of the blob
  float n;           // superellipse exponent (2 = ellipse, higher = squarer)
  float pear;        // heavier bottom
  float lean;        // shear (set from glance)
  float tilt;        // rotation, radians
  float wob;         // wobble amount (fraction of radius)
  float cheek;       // happy: how far the smile cut pushes up
  float droptip;     // sad: drip size 0..1
  float dropdx;      // drip x offset factor (unused, 0)
  float toplid;      // angry: slanted lid strength 0..1
  float dy;          // vertical offset
  float asym;        // curious: left tall/leaning, right small/low
  float bounce;      // happy hop weight 0..1
  float glance;      // glance amount multiplier (curious looks less)
};

static float S3[OUTLINE_N], C3[OUTLINE_N], S5[OUTLINE_N], C5[OUTLINE_N], CA[OUTLINE_N], SA[OUTLINE_N];
static float ECOS[ELLIPSE_N], ESIN[ELLIPSE_N];
static void coreInit() {
  for (int i = 0; i < OUTLINE_N; i++) {
    double a = i * 6.283185307179586 / OUTLINE_N;
    CA[i] = (float)cos(a); SA[i] = (float)sin(a);
    S3[i] = (float)sin(3 * a); C3[i] = (float)cos(3 * a);
    S5[i] = (float)sin(5 * a); C5[i] = (float)cos(5 * a);
  }
  for (int i = 0; i < ELLIPSE_N; i++) {
    double a = i * 6.283185307179586 / ELLIPSE_N;
    ECOS[i] = (float)cos(a); ESIN[i] = (float)sin(a);
  }
}

static inline float frac1(double x) { return (float)(x - floor(x)); }

static inline uint16_t blend565(uint16_t dst, uint16_t src, uint32_t a) {   // a 0..255 = src weight
  uint32_t ia = 255 - a;
  uint32_t dr = (dst >> 11) & 31, dg = (dst >> 5) & 63, db = dst & 31;
  uint32_t sr = (src >> 11) & 31, sg = (src >> 5) & 63, sb = src & 31;
  uint32_t r = (dr * ia + sr * a + 127) / 255;
  uint32_t g = (dg * ia + sg * a + 127) / 255;
  uint32_t b = (db * ia + sb * a + 127) / 255;
  return (uint16_t)((r << 11) | (g << 5) | b);
}

// Anti-aliased scanline polygon fill: 4 sub-scanlines per pixel row, exact horizontal coverage.
// Even-odd rule. Colour is blended over whatever is already in the frame buffer.
static void fillPoly(const Pt *p, int n, uint16_t col) {
  static uint16_t cov[SCR_W + 2];
  float ymin = p[0].y, ymax = p[0].y, xmin = p[0].x, xmax = p[0].x;
  for (int i = 1; i < n; i++) {
    if (p[i].y < ymin) ymin = p[i].y;
    if (p[i].y > ymax) ymax = p[i].y;
    if (p[i].x < xmin) xmin = p[i].x;
    if (p[i].x > xmax) xmax = p[i].x;
  }
  int y0 = (int)floorf(ymin), y1 = (int)floorf(ymax);
  int x0 = (int)floorf(xmin), x1 = (int)floorf(xmax);
  if (y0 < 0) y0 = 0;
  if (y1 > SCR_H - 1) y1 = SCR_H - 1;
  if (x0 < 0) x0 = 0;
  if (x1 > SCR_W - 1) x1 = SCR_W - 1;
  if (y1 < y0 || x1 < x0) return;
  Box b = {x0, y0, x1, y1};
  gBox = boxUnion(gBox, b);
  const float fx0 = (float)x0, fx1 = (float)(x1 + 1);
  for (int y = y0; y <= y1; y++) {
    for (int x = x0; x <= x1; x++) cov[x] = 0;
    bool any = false;
    for (int s = 0; s < 4; s++) {
      float yy = y + (s + 0.5f) * 0.25f;
      float nodes[24];
      int nn = 0;
      for (int i = 0, j = n - 1; i < n; j = i++) {
        float yi = p[i].y, yj = p[j].y;
        if ((yi <= yy) != (yj <= yy)) {
          if (nn < 24) nodes[nn++] = p[i].x + (yy - yi) * (p[j].x - p[i].x) / (yj - yi);
        }
      }
      for (int i = 1; i < nn; i++) {                       // insertion sort
        float v = nodes[i]; int k = i - 1;
        while (k >= 0 && nodes[k] > v) { nodes[k + 1] = nodes[k]; k--; }
        nodes[k + 1] = v;
      }
      for (int k = 0; k + 1 < nn; k += 2) {
        float xa = nodes[k], xb = nodes[k + 1];
        if (xa < fx0) xa = fx0;
        if (xb > fx1) xb = fx1;
        if (xb <= xa) continue;
        any = true;
        int ia = (int)xa, ib = (int)xb;
        if (ia == ib) { cov[ia] += (uint16_t)((xb - xa) * 64.0f + 0.5f); continue; }
        cov[ia] += (uint16_t)((ia + 1 - xa) * 64.0f + 0.5f);
        for (int x = ia + 1; x < ib; x++) cov[x] += 64;
        if (ib <= x1) cov[ib] += (uint16_t)((xb - ib) * 64.0f + 0.5f);
      }
    }
    if (!any) continue;
    uint16_t *row = fb + y * SCR_W;
    for (int x = x0; x <= x1; x++) {
      uint32_t c = cov[x];
      if (!c) continue;
      if (c >= 253) row[x] = col;
      else row[x] = blend565(row[x], col, c);
    }
  }
}

static void fillEllipse(float cx, float cy, float rx, float ry, uint16_t col) {
  Pt q[ELLIPSE_N];
  for (int i = 0; i < ELLIPSE_N; i++) { q[i].x = cx + rx * ECOS[i]; q[i].y = cy + ry * ESIN[i]; }
  fillPoly(q, ELLIPSE_N, col);
}

// Wobbly superellipse blob outline (same formula as jelly.outline()).
static void blobOutline(Pt *out, float cx, float cy, float w, float h, const Params &p,
                        float ph, float ph2) {
  const float e = 2.0f / p.n;
  const float W = p.wob * gWobbleScale;
  const float cph = cosf(ph), sph = sinf(ph), cph2 = cosf(ph2), sph2 = sinf(ph2);
  const float dt = p.droptip;
  for (int i = 0; i < OUTLINE_N; i++) {
    float ca = CA[i], sa = SA[i];
    float x = copysignf(powf(fabsf(ca), e), ca) * w;
    float y = copysignf(powf(fabsf(sa), e), sa) * h;
    // sin(3a+ph) and sin(5a-ph2) from precomputed tables
    float wob = 1.0f + W * (S3[i] * cph + C3[i] * sph) + 0.45f * W * (S5[i] * cph2 - C5[i] * sph2);
    x *= wob; y *= wob;
    if (sa > 0) x *= 1.0f + p.pear * sa;
    if (dt > 0 && sa > 0) {                            // teardrop pinch
      float s2 = sa * sa, s3 = s2 * sa;
      x = x * (1.0f - 0.30f * dt * s3) + dt * p.dropdx * 22.0f * s2;
      y += dt * 10.0f * s3;
    }
    x += p.lean * (-y);
    out[i].x = cx + x; out[i].y = cy + y;
  }
}

static void drawBlob(float cx, float cy, const Params &p, int side, double t, float blink) {
  Pt pts[OUTLINE_N];
  const float w = p.w, h = p.h * blink;
  // wobble phases: ph = t*TAU*0.6 + side*2.1 ; second term uses 1.3*ph (kept continuous via separate fraction)
  const float ph  = TAU_F * frac1(0.6 * gWobbleSpeed * t) + side * 2.1f;
  const float ph2 = TAU_F * frac1(0.78 * gWobbleSpeed * t) + 1.3f * side * 2.1f;
  blobOutline(pts, cx, cy, w, h, p, ph, ph2);
  float tilt = p.tilt * blink;
  if (side == 1) tilt = -tilt;
  if (tilt != 0.0f) {
    float c = cosf(tilt), s = sinf(tilt);
    for (int i = 0; i < OUTLINE_N; i++) {
      float dx = pts[i].x - cx, dy = pts[i].y - cy;
      pts[i].x = cx + dx * c - dy * s;
      pts[i].y = cy + dx * s + dy * c;
    }
  }
  // Option 1: Luminous Jelly — 2-step halo (x1.12 outer glow, x1.05 inner dim) drawn before cheek/lid cuts
  Pt halo[OUTLINE_N];
  for (int i = 0; i < OUTLINE_N; i++) {
    halo[i].x = cx + (pts[i].x - cx) * 1.12f;
    halo[i].y = cy + (pts[i].y - cy) * 1.12f;
  }
  fillPoly(halo, OUTLINE_N, C_EYE_GLOW);
  for (int i = 0; i < OUTLINE_N; i++) {
    halo[i].x = cx + (pts[i].x - cx) * 1.05f;
    halo[i].y = cy + (pts[i].y - cy) * 1.05f;
  }
  fillPoly(halo, OUTLINE_N, C_EYE_DIM);
  fillPoly(pts, OUTLINE_N, C_EYE);
  // Top-left specular glint (~19x11 px, tilted -35 deg) drawn before lid/cheek cuts so blinks & smiles clip cleanly
  if (blink > 0.35f && h > 18.0f) {
    float gs = h < 50.0f ? (h / 50.0f) : 1.0f;
    const float gcx = cx - w * 0.42f, gcy = cy - h * 0.52f;
    const float rx = 9.5f * gs, ry = 5.5f * gs;
    const float ca = 0.81915204f, sa = -0.57357644f;   // cos(-35 deg), sin(-35 deg)
    Pt gl[ELLIPSE_N];
    for (int i = 0; i < ELLIPSE_N; i++) {
      float lx = rx * ECOS[i], ly = ry * ESIN[i];
      gl[i].x = gcx + lx * ca - ly * sa;
      gl[i].y = gcy + lx * sa + ly * ca;
    }
    fillPoly(gl, ELLIPSE_N, C_EYE_HI);
  }
  const float nose = side == 0 ? 1.0f : -1.0f;         // +x points toward the nose for the left blob
  if (p.cheek > 0 && blink > 0.3f) {                   // happy: widened smile cut (~x1.12) clears halo below smile
    fillEllipse(cx, cy + h * (1.0f + 1.11f - p.cheek * 1.2f), w * 1.29f, h * 0.88f, C_BG);
  }
  if (p.toplid > 0.001f && blink > 0.3f) {             // angry: slanted lid, low toward the nose
    float k = p.toplid, top = cy - h, big = 220.0f;
    float xo = cx - nose * big, xi = cx + nose * big;
    float yo = top + h * (0.42f * k);                  // (the render used 0.42/k; identical at k=1)
    float yi = top + h * (1.18f * k);
    Pt q[4] = { {xo, yo}, {xi, yi}, {xi, top - 120.0f}, {xo, top - 120.0f} };
    fillPoly(q, 4, C_BG);
  }
  if (p.droptip > 0.001f && blink > 0.4f) {            // sad: rounded drip hanging from the bottom
    float d = p.droptip;
    float dxs = cx + (side == 0 ? 6.0f : -6.0f);
    float topy = cy + h * 0.55f, ln = 40.0f * d;
    Pt q[4] = { {dxs - 15 * d, topy}, {dxs + 15 * d, topy}, {dxs + 12 * d, topy + ln}, {dxs - 12 * d, topy + ln} };
    fillPoly(q, 4, C_EYE);
    fillEllipse(dxs, topy + ln, 13.0f * d, 15.0f * d, C_EYE);
  }
}

// Draw both blobs (frame buffer must already be cleared where they were). Fills boxes[side].
// gx/gy: glance offset, sx/sy: squash/stretch, bounce[side]: vertical hop, blink: openness 1..0.06
static void renderBlobs(const Params &p, double t, float gx, float gy, float sx, float sy,
                        float bounceL, float bounceR, float blink, Box boxes[2]) {
  const float ex[2] = {90.0f, 230.0f};
  const float bnc[2] = {bounceL, bounceR};
  for (int side = 0; side < 2; side++) {
    gBox = boxEmpty();
    Params q = p;
    q.w = p.w * sx;
    q.h = p.h * sy;
    q.lean = p.lean + gx * 0.010f;
    float a = p.asym;
    if (fabsf(a) > 1e-6f) {                            // curious: left tall & leaning in, right short & low
      if (side == 0) { q.h *= 1.0f + 0.08f * a; q.tilt = -0.20f * a; }
      else { q.h *= 1.0f - 0.20f * a; q.w *= 1.0f + 0.06f * a; q.tilt = 0.10f * a; }
    }
    float cx = ex[side] + gx;
    float cy = 120.0f + gy + p.dy + bnc[side];
    if (fabsf(a) > 1e-6f && side == 1) cy += 12.0f * a;
    if (blink < 1.0f) cy += q.h * (1.0f - blink) * 0.55f;   // settle toward the floor like jelly
    drawBlob(cx, cy, q, side, t, blink);
    if (!boxIsEmpty(gBox)) {                           // grow dirty box by 8 px for halo margin
      gBox.x0 = gBox.x0 > 8 ? gBox.x0 - 8 : 0;
      gBox.y0 = gBox.y0 > 8 ? gBox.y0 - 8 : 0;
      gBox.x1 = gBox.x1 + 8 < SCR_W ? gBox.x1 + 8 : SCR_W - 1;
      gBox.y1 = gBox.y1 + 8 < SCR_H ? gBox.y1 + 8 : SCR_H - 1;
    }
    boxes[side] = gBox;
  }
}

// ---- mood table (same numbers as jelly.py) ----
enum { NEUTRAL, HAPPY, SAD, SURPRISED, SLEEPY, ANGRY, CURIOUS, MOOD_COUNT };
const char *MOOD_NAMES[MOOD_COUNT] = {"neutral", "happy", "sad", "surprised", "sleepy", "angry", "curious"};

static inline Params moodParams(int m) {
  Params p = { 54, 60, 2.3f, 0.07f, 0, 0, 0.03f, 0, 0, 0, 0, 0, 0, 0, 1.0f };   // BASE
  switch (m) {
    case HAPPY:     p.w = 58; p.h = 58; p.cheek = 0.48f; p.bounce = 1.0f; break;
    case SAD:       p.w = 48; p.h = 58; p.droptip = 1.0f; p.tilt = 0.06f; p.dy = -2; break;
    case SURPRISED: p.w = 45; p.h = 70; p.n = 2.1f; p.wob = 0.015f; break;
    case SLEEPY:    p.w = 62; p.h = 25; p.n = 2.6f; p.wob = 0.015f; p.dy = 18; break;
    case ANGRY:     p.w = 54; p.h = 54; p.toplid = 1.0f; break;
    case CURIOUS:   p.asym = 1.0f; p.glance = 0.4f; break;
    default: break;
  }
  return p;
}

static inline Params lerpParams(const Params &a, const Params &b, float u) {
  Params r;
  const float *pa = (const float *)&a, *pb = (const float *)&b;
  float *pr = (float *)&r;
  for (unsigned i = 0; i < sizeof(Params) / sizeof(float); i++) pr[i] = pa[i] + (pb[i] - pa[i]) * u;
  return r;
}

static inline float smooth01(float t) { t = t < 0 ? 0 : (t > 1 ? 1 : t); return t * t * (3 - 2 * t); }
