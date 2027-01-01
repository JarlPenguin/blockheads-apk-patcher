// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 JarlPenguin and contributors.
// Ported from JarlPenguin/blockheads-android-patches at
// df26de96f19bb4cde4cf83e6aff86761b0be50e8 (ensure_geometry and metrics patch),
// with follow-up fixes (2027-01-01):
// refresh on density changes and give the phone limit priority over 4x.
#pragma once

static float jp_scale;
static int jp_density_dpi;

/* Compute and cache scale from full display short-edge pixels, truncated dp,
   and DisplayMetrics.densityDpi. Refresh only when densityDpi changes. */
static float jp_display_scale(int swpx, int swdp, int density_dpi) {
    if (swpx <= 0 || swdp <= 0 || density_dpi <= 0)
        return jp_scale > 0.0f ? jp_scale : 1.0f;
    if (jp_scale > 0.0f && density_dpi == jp_density_dpi)
        return jp_scale;

    float s = (float)swpx / (float)swdp;
    if (s < 1.0f) s = 1.0f;
    if (s > 4.0f) s = 4.0f;

    /* At 415 points the game puts inventory on the right even in portrait.
       Apply the phone limit last, including on displays that need >4x. */
    if (swdp < 600 && swpx / s > 414.0f)
        s = swpx / 414.0f;

    jp_scale = s;
    jp_density_dpi = density_dpi;
    return jp_scale;
}
