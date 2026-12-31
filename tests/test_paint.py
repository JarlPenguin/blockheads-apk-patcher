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
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'paint_test'
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-x', 'c', '-', '-o', str(exe)],
                           input=prefix + source[start:end] + suffix, text=True, check=True)
            subprocess.run([exe], cwd=tmp, check=True, timeout=5)

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_per_panel_retry_hooks(self):
        source = SOURCE.read_text(encoding='utf-8')
        start, end = source.index('#define RETRY_DELAY_MS'), source.index('static int install(void)')
        code = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef void *id, *Class;
typedef const char *SEL;
typedef void (*render_fn)(id, SEL, float, int, int, float);
typedef void (*setwb_fn)(id, SEL, id, id, id);
typedef struct { uint32_t name; id path; int refs, dont_delete; } Texture;
typedef struct { int type; } WB;
typedef struct { int64_t bytes[2]; int used; } Data;
typedef struct { id bg, arrow, raw, out, wb, assoc; } Panel;
static uint32_t TEX_NAME = offsetof(Texture, name), TEX_BASEPATH = offsetof(Texture, path);
static uint32_t IV_BG = offsetof(Panel, bg), IV_ARROW = offsetof(Panel, arrow);
static uint32_t IV_RAW = offsetof(Panel, raw), IV_OUT = offsetof(Panel, out);
static int tex_cls, data_cls, ctx_on = 1, fail_data, fail_bytes, fail_arrow;
static int allocs, clocks, ftries, mtries, logs, renders, setwbs;
static uint32_t fnext, mnext;
static int64_t fake_now;
static const void *akey;
static Texture tmp;
static Data pool[4];
static render_fn g_origRender;
static setwb_fn g_origSetWorkbench;
static void *fake_ctx(void) { return ctx_on ? &ctx_on : NULL; }
static void *(*g_eglGetCurrentContext)(void) = fake_ctx;
static int64_t now_ms(void) { clocks++; return fake_now; }
static SEL selReg(const char *s) { return s; }
static Class getClass(const char *s) { return !strcmp(s, "CPTexture2D") ? &tex_cls : !strcmp(s, "NSMutableData") ? &data_cls : NULL; }
static id getAssoc(id o, const void *k) { assert(!akey || akey == k); akey = k; return ((Panel *)o)->assoc; }
static void setAssoc(id o, const void *k, id v, uintptr_t pol) {
    Panel *p = o; assert(akey == k && pol == 1);
    if (v) assert(((Data *)v)->used); else if (p->assoc) ((Data *)p->assoc)->used = 0;
    p->assoc = v;
}
static id MSG_id(id o, SEL s) {
    if (!strcmp(s, "workbench")) return ((Panel *)o)->wb;
    assert(o == &tex_cls && !strcmp(s, "alloc")); ftries++; tmp = (Texture){ .refs = 1 }; return &tmp;
}
static id MSG_id_id(id o, SEL s, id a) {
    assert(o == &tmp && !strcmp(s, "initWithImagePath:"));
    tmp.name = (fail_arrow && !strcmp(a, "arrow.png")) ? 0 : fnext; return &tmp;
}
static id MSG_id_sz(id o, SEL s, size_t n) {
    assert(o == &data_cls && !strcmp(s, "dataWithLength:") && n == 16); allocs++;
    if (fail_data) return NULL;
    for (int i = 0; i < 4; i++) if (!pool[i].used) { pool[i] = (Data){ { -1, -1 }, 1 }; return &pool[i]; }
    assert(0); return NULL;
}
static void *MSG_p(id o, SEL s) { assert(!strcmp(s, "mutableBytes")); return fail_bytes ? (((Data *)o)->used = 0, NULL) : ((Data *)o)->bytes; }
static int MSG_i(id o, SEL s) { assert(!strcmp(s, "type")); return ((WB *)o)->type; }
static void MSG_v_c(id o, SEL s, char c) { assert(o == &tmp && c == 1); (void)s; tmp.dont_delete = 1; }
static void MSG_v(id o, SEL s) {
    if (!strcmp(s, "release")) { assert(o == &tmp && tmp.refs == 1); tmp.refs = 0; return; }
    Panel *p = o; assert(!strcmp(s, "updateMix")); mtries++;
    ((Texture *)p->raw)->name = mnext; ((Texture *)p->out)->name = mnext;
}
static void LOGI(const char *f, ...) { (void)f; logs++; }
static void LOGV(const char *f, ...) { (void)f; }
static void orig_render(id s, SEL c, float dt, int tx, int ty, float sc) { (void)s; (void)c; (void)dt; (void)tx; (void)ty; (void)sc; renders++; }
static void orig_setwb(id s, SEL c, id wb, id bh, id it) { (void)c; (void)bh; (void)it; ((Panel *)s)->wb = wb; setwbs++; }
''' + source[start:end] + r'''
static void step(Panel *p, int64_t t) { allocs = clocks = ftries = mtries = logs = 0; fake_now = t; my_render(p, "render:", 0.016f, 0, 0, 1.0f); }
int main(void) {
    WB easel = { 24 }, other = { 23 };
    Texture abg = { 1, "bg.png", 0, 0 }, aar = { 2, "arrow.png", 0, 0 }, araw = { 3, NULL, 0, 0 }, aout = { 4, NULL, 0, 0 };
    Texture bbg = { 0, "bg.png", 0, 0 }, bar = { 0, "arrow.png", 0, 0 }, braw = { 0, NULL, 0, 0 }, bout = { 0, NULL, 0, 0 };
    Panel a = { &abg, &aar, &araw, &aout, &easel, NULL }, b = { &bbg, &bar, &braw, &bout, &easel, NULL };
    g_origRender = orig_render; g_origSetWorkbench = orig_setwb;
    step(&a, 0); assert(renders == 1 && !clocks && !allocs && !ftries && !mtries && !logs && !a.assoc);
    abg.name = aar.name = araw.name = aout.name = 0; ctx_on = 0; step(&a, 0);
    assert(renders == 2 && !clocks && !allocs && !ftries && !mtries && !logs && !a.assoc);
    ctx_on = 1; a.wb = &other; fnext = 5; step(&a, 0);
    assert(abg.name == 5 && aar.name == 5 && !mtries && !clocks && !allocs && logs == 1 && !a.assoc);
    a.wb = NULL; step(&a, 0); assert(!mtries && !clocks && !allocs && !logs && !a.assoc);
    a.wb = &easel; fail_data = 1; step(&a, 0); assert(mtries == 1 && allocs == 1 && !logs && !a.assoc);
    fail_data = 0; fail_bytes = 1; step(&a, 0); assert(mtries == 1 && allocs == 1 && !logs && !a.assoc);
    fail_bytes = 0; abg.name = aar.name = 0; fnext = 0; step(&a, 1000);
    assert(ftries == 2 && mtries == 1 && allocs == 1 && !logs && a.assoc);
    step(&a, 1499); assert(!ftries && !mtries && !allocs && !logs && a.assoc);
    step(&b, 1499); assert(ftries == 2 && mtries == 1 && allocs == 1 && !logs && b.assoc && b.assoc != a.assoc);
    fnext = 7; mnext = 8; fail_arrow = 1; step(&a, 1500);
    assert(ftries == 2 && mtries == 1 && abg.name == 7 && !aar.name && araw.name == 8 && aout.name == 8 && logs == 1 && a.assoc);
    araw.name = 0; step(&a, 1600); assert(!ftries && mtries == 1 && araw.name == 8 && logs == 1 && a.assoc);
    fail_arrow = 0; fnext = 9; step(&a, 2000); assert(ftries == 1 && !mtries && aar.name == 9 && logs == 1 && !a.assoc);
    step(&a, 2001); assert(!clocks && !allocs && !ftries && !mtries && !logs && !a.assoc);
    ctx_on = 0; my_setWorkbench(&b, "setWorkbench:blockhead:craftableItemObject:", &easel, NULL, NULL);
    assert(setwbs == 1 && !b.assoc);
    ctx_on = 1; fnext = 11; mnext = 12; step(&b, 1601);
    assert(ftries == 2 && mtries == 1 && bbg.name == 11 && bar.name == 11 && braw.name == 12 && bout.name == 12 && logs == 1 && !b.assoc);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'paint_retry_test'
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', str(exe)],
                           input=code, text=True, check=True)
            subprocess.run([exe], cwd=tmp, check=True, timeout=5)
