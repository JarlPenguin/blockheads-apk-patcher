// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 JarlPenguin and contributors.
// Ported from JarlPenguin/blockheads-android-patches at
// df26de96f19bb4cde4cf83e6aff86761b0be50e8 (ensure_geometry and metrics patch):
// - min physical display short edge / density truncated to dp (swpx, swdp)
// - private tablet threshold: swdp >= 600 (replaces TABLET env var)
// - phone width limit: 414 pt, then clamp to [1.0, 4.0]
// - cache first valid scale; ignore invalid metrics without caching
// - no 320x480 minimum, no environment variables
// - density refresh and >4x phone repair intentionally omitted
#pragma once

static float jp_scale;

/* Compute and cache the first valid scale from real display short-edge pixels
   and truncated dp. Returns fallback 1.0f until valid metrics arrive. */
static float jp_display_scale(int swpx, int swdp) {
    if (jp_scale > 0.0f) return jp_scale;
    if (swpx <= 0 || swdp <= 0) return 1.0f;

    float s = (float)swpx / (float)swdp;

    /* The game branches on a hardcoded 415-point width to choose phone vs
       tablet layout (inventory placement, D-pad, carousel spacing). dp runs
       a little wider than iOS points, so a large phone can cross the line
       and get tablet layout in portrait. Pin those to the widest phone
       profile the game was authored for. */
    int is_tablet = swdp >= 600;
    if (!is_tablet) {
        const float phone_max_pt = 414.0f;
        if ((float)swpx / s > phone_max_pt)
            s = (float)swpx / phone_max_pt;
    }

    if (s < 1.0f) s = 1.0f;
    if (s > 4.0f) s = 4.0f;

    jp_scale = s;
    return jp_scale;
}
