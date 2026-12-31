import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import native, profile, providers


PORT = 'paint=jarlpenguin'
RENDER = 'PaintMixUI.render:translation:pinchScale:'
SET_WB = 'PaintMixUI.setWorkbench:blockhead:craftableItemObject:'
UPDATE_MIX = 'PaintMixUI.updateMix'
SOURCE = profile.PATCHES / 'jarlpenguin/paint/paintmixfix.c'


def run_hooks(code):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'paint_test'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                       input=code, text=True, check=True, timeout=30)
        subprocess.run([exe], cwd=tmp, check=True, timeout=5)


class PaintTests(unittest.TestCase):
    def test_loader_and_selector_claims(self):
        module, = providers.resolve(overrides=[PORT]).modules
        self.assertEqual(module.sources, (SOURCE,))
        text = SOURCE.read_text(encoding='utf-8')
        self.assertEqual(module.library, 'paintmixfix')
        self.assertEqual(module.ldlibs, ('-llog', '-ldl'))
        self.assertEqual(module.initialization, ('constructor',))
        self.assertEqual((module.after, module.before), (('fixes',), ('lan',)))
        self.assertFalse(module.jni or module.java or module.edits or module.requires)
        self.assertIn('__attribute__((constructor))', text)
        self.assertNotIn('JNI_OnLoad', text)

        classes = re.findall(r'\bcls\s*=\s*getClass\("([^"]+)"\);', text)
        self.assertEqual(classes, ['PaintMixUI'])
        hooked = tuple(f'{classes[0]}.{sel}' for sel in re.findall(r'\bhook\(\s*cls,\s*"([^"]+)"', text))
        self.assertEqual(hooked, (RENDER, SET_WB))
        self.assertEqual(module.hooks, hooked)

    def test_replacement_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                return fixes, screen, patch.read_bytes()

            for preset in ('split', 'candidate'):
                with self.subTest(preset=preset):
                    control = providers.resolve(preset)
                    full = prepare(control)
                    self.assertEqual(control.providers['paint'], 'moyai')
                    self.assertEqual(control.hooks[UPDATE_MIX], ['paint=moyai'])
                    self.assertEqual(control.hooks[RENDER], ['paint=moyai'])
                    self.assertNotIn(SET_WB, control.hooks)
                    self.assertIn(b'FIX("paint"', full[0])

                    off = providers.resolve(preset, disable=['paint'])
                    stock = prepare(off)
                    self.assertNotIn(UPDATE_MIX, off.hooks)
                    self.assertNotIn(RENDER, off.hooks)
                    self.assertNotIn(SET_WB, off.hooks)
                    self.assertNotIn(b'FIX("paint"', stock[0])
                    self.assertNotIn(b'PaintMixUI', stock[0])
                    self.assertEqual(stock[1:], full[1:])

                    port = providers.resolve(preset, overrides=[PORT])
                    fixes, screen, diff = prepare(port)
                    self.assertEqual(port.providers, {**control.providers, 'paint': 'jarlpenguin'})
                    self.assertEqual(port.hooks, {**off.hooks, RENDER: [PORT], SET_WB: [PORT]})
                    self.assertEqual(fixes, stock[0])
                    self.assertEqual(diff, stock[2])
                    self.assertEqual(screen.count(b'"paintmixfix"'), 1)
                    self.assertEqual(screen.replace(b'"paintmixfix", ', b''), stock[1])
                    expected = control.libraries.copy()
                    expected.insert(expected.index('lan'), 'paintmixfix')
                    self.assertEqual(port.libraries, expected)
                    self.assertEqual(prepare(providers.resolve(preset)), full)

    def test_paint_without_libfixes(self):
        plan = providers.resolve(disable=[f for f in native.FEATURES if f != 'paint'],
                                 overrides=[PORT])
        self.assertEqual(plan.libraries, ['display', 'paintmixfix', 'lan', 'drawfix', 'exportworld'])
        with tempfile.TemporaryDirectory() as tmp:
            _, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
            self.assertNotIn('fixes.c', [p.name for p in sources])
            screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
            self.assertIn(b'"display", "paintmixfix", "lan"', screen)

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_heal_file_texture(self):
        source = SOURCE.read_text(encoding='utf-8')
        start = source.index('static int heal_file_texture')
        end = source.index('static void heal_paintmix', start)
        prefix = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef void *id, *Class;
typedef const char *SEL;
typedef struct { uint32_t name; id path; int refs, dont_delete; } Texture;
static uint32_t TEX_NAME = offsetof(Texture, name), TEX_BASEPATH = offsetof(Texture, path), next_name;
static int cls_tag, allocs, inits, dont_deletes, releases, fail_init;
static id last_path;
static Texture tmp;
static SEL selReg(const char *s) { return s; }
static Class getClass(const char *s) { return strcmp(s, "CPTexture2D") ? NULL : &cls_tag; }
static id MSG_id(id o, SEL s) {
    assert(o == &cls_tag && !strcmp(s, "alloc"));
    allocs++; tmp = (Texture){ .refs = 1 }; return &tmp;
}
static id MSG_id_id(id o, SEL s, id a) {
    assert(o == &tmp && !strcmp(s, "initWithImagePath:"));
    inits++; last_path = a;
    if (fail_init) { tmp.refs = 0; return NULL; }
    tmp.name = next_name; return &tmp;
}
static void MSG_v_c(id o, SEL s, char c) {
    assert(o == &tmp && !strcmp(s, "setDontDeleteTextureOnRelease:") && c == 1);
    dont_deletes++; tmp.dont_delete = c;
}
static void MSG_v(id o, SEL s) {
    assert(o == &tmp && !strcmp(s, "release") && tmp.refs == 1 && (!tmp.name || tmp.dont_delete));
    tmp.refs = 0; releases++;
}
static void LOGV(const char *fmt, ...) { (void)fmt; }
'''
        suffix = r'''
int main(void) {
    const char *bg = "paintMixBackground.png";
    Texture tex = {0};
    assert(!heal_file_texture(&tex, "nopath") && !allocs);
    tex.path = (id)bg; fail_init = 1;
    assert(!heal_file_texture(&tex, "fail") && !tex.name && !tmp.refs && !dont_deletes && !releases);
    fail_init = 0;
    assert(!heal_file_texture(&tex, "zero") && !tex.name && !tmp.refs && !dont_deletes && releases == 1);
    allocs = inits = dont_deletes = releases = 0; next_name = 42;
    assert(heal_file_texture(&tex, "bg") == 1 && tex.name == 42 && last_path == bg);
    assert(allocs == 1 && inits == 1 && dont_deletes == 1 && releases == 1 && !tmp.refs);
    allocs = inits = dont_deletes = releases = 0; next_name = 99;
    assert(!heal_file_texture(&tex, "bg") && tex.name == 42 && !allocs && !inits && !releases);
    return 0;
}
'''
        run_hooks(prefix + source[start:end] + suffix)

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_per_panel_retry_hooks(self):
        source = SOURCE.read_text(encoding='utf-8')
        # Control which uploads fail. The file loader itself is exercised above.
        retries = source[source.index('#define RETRY_MIN_MS'):source.index('static int heal_file_texture')]
        hooks = source[source.index('static void heal_paintmix'):source.index('static int install(void)')]
        prefix = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef void *id, *Class;
typedef const char *SEL;
typedef void (*render_fn)(id, SEL, float, int, int, float);
typedef void (*setwb_fn)(id, SEL, id, id, id);
typedef struct { uint32_t name; } Texture;
typedef struct { int type; } Workbench;
typedef struct { id bg, arrow, raw, out, bench, assoc; } Panel;
static uint32_t TEX_NAME = offsetof(Texture, name);
static uint32_t IV_BG = offsetof(Panel, bg), IV_ARROW = offsetof(Panel, arrow);
static uint32_t IV_RAW = offsetof(Panel, raw), IV_OUT = offsetof(Panel, out);
static int data_cls, has_ctx = 1, allocs, clocks, file_tries, mix_tries, renders;
static uint32_t next_file, next_mix;
static int64_t now_clock, mix_cost;
static const void *assoc_key;
static render_fn g_origRender;
static setwb_fn g_origSetWorkbench;
static void *fake_ctx(void) { return has_ctx ? &has_ctx : NULL; }
static void *(*g_eglGetCurrentContext)(void) = fake_ctx;
static int64_t now_ms(void) { clocks++; return now_clock; }
static SEL selReg(const char *s) { return s; }
static Class getClass(const char *s) { return strcmp(s, "NSMutableData") ? NULL : &data_cls; }
static id getAssoc(id o, const void *k) { assoc_key = k; return ((Panel *)o)->assoc; }
static void setAssoc(id o, const void *k, id v, uintptr_t pol) {
    Panel *p = o; assert(assoc_key == k && pol == 1);
    if (!v) free(p->assoc);
    p->assoc = v;
}
static id MSG_id(id o, SEL s) { assert(!strcmp(s, "workbench")); return ((Panel *)o)->bench; }
static id MSG_id_sz(id o, SEL s, size_t n) {
    assert(o == &data_cls && !strcmp(s, "dataWithLength:"));
    allocs++; return calloc(1, n);
}
static void *MSG_p(id o, SEL s) { assert(!strcmp(s, "mutableBytes")); return o; }
static int MSG_i(id o, SEL s) { assert(!strcmp(s, "type")); return ((Workbench *)o)->type; }
static void MSG_v(id o, SEL s) {
    Panel *p = o; assert(!strcmp(s, "updateMix"));
    mix_tries++; now_clock += mix_cost;
    ((Texture *)p->raw)->name = ((Texture *)p->out)->name = next_mix;
}
static void LOGI(const char *f, ...) { (void)f; }
static void LOGV(const char *f, ...) { (void)f; }
static void orig_render(id s, SEL c, float d, int x, int y, float sc) {
    assert(s && !strcmp(c, "render:translation:pinchScale:"));
    assert(d == 0.016f && x == -2 && y == 7 && sc == 1.25f);
    renders++;
}
static void orig_setwb(id s, SEL c, id wb, id bh, id it) {
    (void)c; (void)bh; (void)it; ((Panel *)s)->bench = wb;
}
static int heal_file_texture(id tex, const char *what) {
    Texture *t = tex; (void)what;
    if (!t || t->name) return 0;
    file_tries++; t->name = next_file; return t->name != 0;
}
'''
        suffix = r'''
static void frame(Panel *p, int64_t t) {
    allocs = clocks = file_tries = mix_tries = renders = 0;
    now_clock = t;
    my_render(p, "render:translation:pinchScale:", 0.016f, -2, 7, 1.25f);
    assert(renders == 1);
}
int main(void) {
    Workbench easel = { 24 }, other = { 23 };
    Texture abg = { 1 }, aar = { 2 }, araw = { 3 }, aout = { 4 };
    Texture bbg = { 0 }, bar = { 0 }, braw = { 0 }, bout = { 0 };
    Panel a = { &abg, &aar, &araw, &aout, &easel, NULL };
    Panel b = { &bbg, &bar, &braw, &bout, &easel, NULL };
    g_origRender = orig_render; g_origSetWorkbench = orig_setwb;

    /* Healthy draws and draws without GL never start a retry. */
    frame(&a, 0); assert(!clocks && !allocs && !file_tries && !mix_tries && !a.assoc);
    abg.name = aar.name = araw.name = aout.name = 0; has_ctx = 0;
    frame(&a, 0); assert(!clocks && !allocs && !file_tries && !mix_tries && !a.assoc);
    has_ctx = 1; a.bench = &other; next_file = 5;
    frame(&a, 0);
    assert(abg.name == 5 && aar.name == 5 && file_tries == 2 && !mix_tries && !clocks && !a.assoc);

    /* Each deadline starts when the previous rebuild finishes. */
    a.bench = &easel; mix_cost = 10;
    const int64_t delays[] = { 100, 200, 400, 500, 500 };
    int64_t t = 1000;
    frame(&a, t);
    assert(mix_tries == 1 && allocs == 1 && a.assoc);
    t += mix_cost;
    for (int i = 0; i < 5; i++) {
        frame(&a, t + delays[i] - 1); assert(!mix_tries && !allocs && clocks == 1 && a.assoc);
        frame(&a, t + delays[i]); assert(mix_tries == 1 && !allocs && a.assoc);
        t += delays[i] + mix_cost;
    }
    /* New file failures and panel B start immediately while A's preview waits. */
    mix_cost = 0; abg.name = aar.name = 0; next_file = 0;
    frame(&a, t + 10); assert(file_tries == 2 && !mix_tries && a.assoc);
    frame(&b, t + 20);
    assert(file_tries == 2 && mix_tries == 1 && b.assoc && b.assoc != a.assoc);
    has_ctx = 0;
    my_setWorkbench(&b, "setWorkbench:blockhead:craftableItemObject:", &easel, NULL, NULL);
    assert(!b.assoc);
    has_ctx = 1; next_file = 11; next_mix = 12;
    frame(&b, t + 30); assert(file_tries == 2 && mix_tries == 1 && !b.assoc);
    assert(bbg.name == 11 && bar.name == 11 && braw.name == 12 && bout.name == 12);

    /* A's preview recovers, then fails again while its files are still pending. */
    next_file = 0; next_mix = 8;
    frame(&a, t + 109); assert(!file_tries && !mix_tries);
    frame(&a, t + 110); assert(file_tries == 2 && !mix_tries);
    frame(&a, t + 310); assert(file_tries == 2 && !mix_tries && a.assoc);
    frame(&a, t + 500);
    assert(araw.name == 8 && aout.name == 8 && mix_tries == 1 && !file_tries && a.assoc);
    araw.name = 0; next_mix = 0;
    frame(&a, t + 510); assert(mix_tries == 1 && !file_tries && a.assoc);
    frame(&a, t + 609); assert(!mix_tries && !file_tries && a.assoc);
    frame(&a, t + 610); assert(mix_tries == 1 && !file_tries && a.assoc);
    next_file = 7; next_mix = 9;
    frame(&a, t + 810);
    assert(abg.name == 7 && aar.name == 7 && araw.name == 9 && aout.name == 9 && !a.assoc);
    frame(&a, t + 811); assert(!clocks && !allocs && !file_tries && !mix_tries && !a.assoc);
    return 0;
}
'''
        run_hooks(prefix + retries + hooks + suffix)
