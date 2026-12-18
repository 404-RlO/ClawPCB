/* B10 phase 1: integer costs for a 0.1 mm grid, one unit per 0.01 mm
 * in the original straight-step metric. Soft penalties preserve escapes.
 * k = E, NE, N, NW, W, SW, S, SE. A via resets a continuous run. */
#ifndef B10_DIRECTION_H
#define B10_DIRECTION_H
static int policy;
static inline int direction_extra(int mode, int bottom, int k, int run) {
    if (!mode) return 0;
    if (!(k & 1)) return ((k == 0 || k == 4) == bottom) ? 1 : 0;
    /* 7 diagonal steps = 0.990 mm; 21 = 2.970 mm. */
    return 7 + (mode >= 2 ? (run > 7 ? 10 : 0) + (run > 21 ? 8 : 0) : 0);
}
#endif
