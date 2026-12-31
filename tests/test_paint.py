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
