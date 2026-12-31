import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from patching import native, profile, providers


PORT = 'paint=jarlpenguin'
RENDER = 'PaintMixUI.render:translation:pinchScale:'
SET_WB = 'PaintMixUI.setWorkbench:blockhead:craftableItemObject:'
UPDATE_MIX = 'PaintMixUI.updateMix'
SOURCE = profile.PATCHES / 'jarlpenguin/paint/paintmixfix.c'
SOURCE_SHA256 = '906ea2ec3f6e9c1b675c7d3c7907d09ef8f5cc6bc5ca8cd954abe67a057b762b'


class PaintTests(unittest.TestCase):
    def test_source_identity_and_selector_claims(self):
        module, = providers.resolve(overrides=[PORT]).modules
        self.assertEqual(module.sources, (SOURCE,))
        raw = SOURCE.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), SOURCE_SHA256)
        text = raw.decode('utf-8')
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
