/* Host model: Foundation supplies cluster boundaries and the game's font
   supplies a fit decision. No assumptions about individual glyph widths. */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>

typedef void *id;
static uint32_t length, capacity, calls, starts[1025], outputs[1025];

static uint32_t clusterStart(id raw, uint32_t index) {
    assert(raw == starts && index < length && index <= 1024);
    return starts[index];
}

static id wrapIfFits(id font, id raw, uint32_t n, uint32_t keep) {
    assert(font == &capacity && raw == starts && n == length);
    assert(keep <= length && keep <= 1024);
    assert(keep == length || starts[keep] == keep);
    assert(++calls <= 13);
    return keep <= capacity ? &outputs[keep] : NULL;
}

#include "paste.h"

static void check(uint32_t n, uint32_t fit, uint32_t expected) {
    length = n;
    capacity = fit;
    calls = 0;
    assert(fitSign(&capacity, starts, n) == &outputs[expected]);
    if (fit >= n) assert(calls == 1);
}

int main(void) {
    for (uint32_t i = 0; i <= 1024; ++i) starts[i] = i;
    check(0, 0, 0);
    check(5, 5, 5);
    check(6, 5, 5);
    assert(calls == 2);
    check(12, 0, 0);
    check(1000000, 96, 96);
    check(UINT32_MAX, 1024, 1024);

    /* Model a surrogate pair, a combining sequence and a cluster spanning
       the cap. No slice may bisect any of them, including failed probes. */
    starts[5] = 4;
    starts[7] = starts[8] = 6;
    starts[1024] = 1023;
    check(6, 5, 4);
    check(9, 7, 6);
    check(1000000, 1024, 1023);
    for (uint32_t i = 0; i < 1024; ++i) check(1024, i, starts[i]);

    for (uint32_t i = 1; i <= 1024; ++i) starts[i] = 0;
    check(1024, 256, 0);
    check(1000000, 256, 0);
}
