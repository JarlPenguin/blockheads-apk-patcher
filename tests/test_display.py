import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build_split as build
from patching import display, profile, providers


MATH_TEST = r'''
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "integration/display/window.c.inc"
#include "integration/display/scale.c.inc"

_Static_assert(sizeof(Window) == 10 * sizeof(int), "Window must hold 10 ints");

static void check(const char *name, float got, float want) {
    if (!isfinite(got) || fabsf(got - want) > 1e-5f) {
        fprintf(stderr, "%s: got %.7f, expected %.7f\n", name, got, want);
        exit(1);
    }
}

static void reset(void) { jp_scale = 0.0f; jp_density_dpi = 0; }

static float calc(int swpx, int swdp, int real_dpi) {
    Window w = {.swpx = swpx, .swdp = swdp, .real_dpi = real_dpi};
    reset();
    return scale_for(&w);
}

int main(void) {
    /* Refresh only on full DisplayMetrics.densityDpi change (1080px: 420 -> 480 -> 420). */
    reset();
    check("init_invalid_zero", jp_display_scale(0, 0, 0), 1.0f);
    check("init_invalid_dpi", jp_display_scale(1080, 411, 0), 1.0f);
    check("init_invalid_neg", jp_display_scale(-1, 411, 420), 1.0f);
    check("dpi_420", jp_display_scale(1080, 411, 420), 1080.0f / 411.0f);
    check("same_dpi_new_dims", jp_display_scale(1440, 480, 420), 1080.0f / 411.0f);
    check("invalid_after_valid", jp_display_scale(0, 0, 480), 1080.0f / 411.0f);
    check("invalid_dp_new_dpi", jp_display_scale(1080, 0, 480), 1080.0f / 411.0f);
    check("invalid_dpi_after_valid", jp_display_scale(1080, 360, -1), 1080.0f / 411.0f);
    check("dpi_480", jp_display_scale(1080, 360, 480), 3.0f);
    check("dpi_420_again", jp_display_scale(1080, 411, 420), 1080.0f / 411.0f);

    /* Synthetic portrait pane inside a landscape physical display keeps real display scale. */
    reset();
    Window pane = {.w = 600, .h = 1080, .orientation = 1, .top = 80, .sides = 12, .bottom = 24,
                   .dpi = 480, .swpx = 1080, .swdp = 411, .real_dpi = 420};
    check("portrait_pane_in_landscape", scale_for(&pane), 1080.0f / 411.0f);
    pane.w = 2400; pane.h = 900; pane.orientation = 3; pane.top = 0; pane.sides = 48;
    check("pane_resize_rotate_cutout", scale_for(&pane), 1080.0f / 411.0f);

    /* Phone <=414 short-edge cap, including high-resolution phones above 4.0x. */
    check("phone_414_limit", calc(1440, 480, 480), 1440.0f / 414.0f);
    check("phone_exact_414", calc(1080, 414, 420), 1080.0f / 414.0f);
    check("below_tablet_599", calc(1199, 599, 320), 1199.0f / 414.0f);
    check("phone_1656", calc(1656, 414, 640), 4.0f);
    check("phone_1660", calc(1660, 415, 640), 1660.0f / 414.0f);
    check("phone_1800", calc(1800, 450, 640), 1800.0f / 414.0f);
    check("phone_1800_low_dp", calc(1800, 300, 960), 1800.0f / 414.0f);
    check("phone_small_high_scale", calc(1200, 240, 800), 4.0f);
    for (int pixels = 1656; pixels < 2400; pixels++) {
        if (pixels / calc(pixels, pixels / 4, 640) >= 415.0f) {
            fprintf(stderr, "portrait phone reached the tablet layout at %d px\n", pixels);
            exit(1);
        }
    }
    check("no_320x480", calc(480, 240, 320), 2.0f);

    /* Tablets keep the normal [1.0, 4.0] clamp with no 414 cap. */
    check("tablet_600", calc(1200, 600, 320), 2.0f);
    check("tablet_high_dp", calc(1600, 800, 320), 2.0f);
    check("tablet_clamp_min", calc(800, 1066, 120), 1.0f);
    check("tablet_clamp_max", calc(3000, 600, 800), 4.0f);
    return 0;
}
'''


class DisplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_scale_math_and_window_size(self):
        src, exe = self.root / 'scale_test.c', self.root / 'scale_test'
        src.write_text(MATH_TEST, encoding='utf-8')
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', profile.PATCHES, src, '-lm', '-o', exe], check=True)
        subprocess.run([exe], check=True, timeout=10)

    def test_checked_single_match_anchors(self):
        orig_c, orig_java = (profile.PATCHES / 'display.c').read_bytes(), (profile.JAVA / 'Screen.java').read_bytes()
        for anchor in (display.C_WINDOW, display.C_SCALE):
            for bad in (orig_c.replace(anchor, b'', 1), orig_c + anchor):
                with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                    display.adapt_c(bad)
        for bad in (orig_java.replace(display.JAVA_MEASURE, b'', 1), orig_java + display.JAVA_MEASURE):
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                display.adapt_java(bad)

    def test_generated_outputs_and_rollback(self):
        generated = self.root / 'selected/display.c'
        baseline = None
        for choice in ('moyai', 'jarlpenguin', 'moyai', 'stock', 'jarlpenguin', 'moyai'):
            plan = providers.resolve(overrides=[f'display={choice}'])
            diff, sources, java = profile.prepare(self.root, plan.enabled, plan.libraries, display=plan.providers['display'])
            screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
            self.assertEqual(generated.exists(), choice == 'jarlpenguin')
            if choice == 'jarlpenguin':
                self.assertEqual([p.stem for p in sources], list(profile.LIBRARIES))
                self.assertEqual(sources[0], generated)
                self.assertEqual(diff.read_bytes(), (profile.PATCHES / 'game.patch').read_bytes())
                self.assertIn(b'jp_display_scale', generated.read_bytes())
                self.assertNotIn(b'320 x 480', generated.read_bytes())
                self.assertIn(b'dm.densityDpi};', screen)
            elif choice == 'moyai':
                self.assertEqual(sources[0], profile.PATCHES / 'display.c')
                state = (diff.read_bytes(), screen, [p.read_bytes() for p in sources])
                baseline = state if baseline is None else baseline
                self.assertEqual(state, baseline)
            else:
                self.assertNotIn('display', [p.stem for p in sources])
                self.assertNotIn(b'getRealMetrics', screen)
        for enabled, mode, error in ((set(), 'jarlpenguin', 'Inconsistent'), ({'display'}, 'stock', 'Inconsistent'),
                                     ({'display'}, 'bogus', 'Unknown display provider')):
            with self.assertRaisesRegex(ValueError, error):
                profile.prepare(self.root, enabled, display=mode)

    def test_cache_and_report_include_every_input(self):
        expected = [p.relative_to(profile.ROOT).as_posix() for p in display.INPUTS]
        copies = []
        for path in display.INPUTS:
            copy = self.root / 'inputs' / path.relative_to(profile.ROOT)
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(path.read_bytes())
            copies.append(copy)
        custom = providers.Provider('display', 'jarlpenguin', headers=tuple(copies))
        entries = tuple(custom if p == providers.DISPLAY else p for p in providers.PROVIDERS)
        args = SimpleNamespace(java=self.root, apk=self.root / 'original.apk', build=self.root,
                               prefer64=False, profile='split')
        args.apk.touch()
        (self.root / 'toolchains/llvm/prebuilt/host').mkdir(parents=True)
        with patch.object(providers, 'DISPLAY', custom), patch.object(providers, 'PROVIDERS', entries), \
                patch.object(build, 'NDK', self.root), patch.object(build, 'run'), \
                patch.object(build.edits, 'apply'), patch.object(build.binary, 'apply') as apply_bin:
            plan = providers.resolve(disable=['adaptive-icon'], overrides=['display=jarlpenguin'])
            diff, sources, _ = profile.prepare(self.root, plan.enabled, plan.libraries, display='jarlpenguin')
            with patch.object(providers.profile, 'ROOT', self.root / 'inputs'):
                report = json.loads(plan.report())
                self.assertEqual(report['modules']['display']['inputs'], expected)
                self.assertNotIn('display', report['omitted_upstream'])
                build.patch_game(args, diff, sources, plan.enabled, plan).touch()
                build.patch_game(args, diff, sources, plan.enabled, plan)
                self.assertEqual(apply_bin.call_count, 1)
                for n, copy in enumerate(copies, 2):
                    copy.write_bytes(copy.read_bytes() + b' ')
                    build.patch_game(args, diff, sources, plan.enabled, plan)
                    self.assertEqual(apply_bin.call_count, n)
