// SPDX-License-Identifier: GPL-3.0-only
// 2026-12-29: bounded paste handling for the sign getter.

/* The game wraps a whole NSString and allocates intermediate strings. Bound
   both the first wrap and the number of retries. 1024 UTF-16 units leaves
   ample room for combining marks even on three lines of narrow glyphs.
   clusterStart looks up an index in the ORIGINAL string, never a slice. */
static id fitSign(id font, id raw, uint32_t length) {
    const uint32_t limit = 1024;
    uint32_t high = length > limit ? clusterStart(raw, limit) : length;
    id result = wrapIfFits(font, raw, length, high);
    if (result || !high) return result;

    /* Retain the two-wrap fast path for a single keystroke spilling over. */
    high = clusterStart(raw, high - 1);
    result = wrapIfFits(font, raw, length, high);
    if (result || !high) return result;

    /* Search raw indices, rounding only the tested prefix down to a composed
       character boundary. Advancing low to mid guarantees progress even if
       several indices map to the same boundary. Return only a verified fit. */
    uint32_t low = 0, best = 0;
    while (high - low > 1) {
        uint32_t mid = low + (high - low) / 2;
        uint32_t keep = clusterStart(raw, mid);
        if (keep <= best) {
            low = mid;
            continue;
        }
        id candidate = wrapIfFits(font, raw, length, keep);
        if (candidate) {
            result = candidate;
            best = keep;
            low = mid;
        } else {
            high = mid;
        }
    }
    return result ? result : wrapIfFits(font, raw, length, 0);
}
