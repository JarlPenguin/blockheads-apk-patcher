import tempfile
import unittest
from pathlib import Path

from patching import native, profile, providers


EXIT = 'GameView.actuallyDoExitWorldRightNowReallyNow'
PORT = 'sounds=jarlpenguin'


class SoundTests(unittest.TestCase):
    def test_exit_replacement_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                return fixes, screen, patch.read_bytes()

            control = providers.resolve()
            full = prepare(control)
            self.assertEqual(control.hooks[EXIT], ['sounds=moyai'])
            self.assertIn(b'FIX("sounds"', full[0])
            off = providers.resolve(disable=['sounds'])
            stock = prepare(off)
            self.assertNotIn(EXIT, off.hooks)
            self.assertNotIn(b'actuallyDoExitWorldRightNowReallyNow', stock[0])
            self.assertEqual(stock[1:], full[1:])

            port = providers.resolve(overrides=[PORT])
            fixes, screen, diff = prepare(port)
            self.assertEqual(port.hooks, {**off.hooks, EXIT: [PORT]})
            self.assertEqual(fixes, stock[0])
            self.assertIn(b'FIX("music"', fixes)
            self.assertEqual(diff, stock[2])
            self.assertEqual(screen.count(b'"sfxexitfix"'), 1)
            self.assertEqual(screen.replace(b'"sfxexitfix", ', b''), full[1])
            module, = port.modules
            self.assertEqual(module.initialization, ('constructor',))
            self.assertFalse(module.jni or module.java or module.edits or module.resources)
            self.assertEqual(prepare(providers.resolve()), full)

    def test_independent_audio_selection(self):
        for preset in ('split', 'candidate'):
            with self.subTest(preset=preset):
                base = providers.resolve(preset)
                plan = providers.resolve(preset, overrides=[PORT])
                self.assertEqual(base.providers['sounds'], 'moyai')
                self.assertEqual(plan.providers, {**base.providers, 'sounds': 'jarlpenguin'})
                self.assertEqual(plan.hooks, {**base.hooks, EXIT: [PORT]})
                expected = base.libraries.copy()
                expected.insert(expected.index('lan'), 'sfxexitfix')
                self.assertEqual(plan.libraries, expected)

        plan = providers.resolve(disable=[f for f in native.FEATURES if f != 'sounds'],
                                 overrides=[PORT])
        self.assertEqual(plan.libraries, ['display', 'sfxexitfix', 'lan', 'drawfix', 'exportworld'])
