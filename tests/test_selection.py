import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import native, profile, providers


PORT = 'selection=jarlpenguin'
ACTIVE = 'GameView.didBecomeActive'
RESET = 'MainMenuUI.selectMostRecentlyPlayedWorld'


class SelectionTests(unittest.TestCase):
    def test_replacement_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                return fixes, patch.read_bytes(), screen

            for preset in ('split', 'candidate'):
                with self.subTest(preset=preset):
                    control = providers.resolve(preset)
                    full = prepare(control)
                    self.assertEqual(control.hooks[ACTIVE], ['selection=moyai'])
                    self.assertEqual(control.hooks[RESET], ['selection=moyai'])
                    self.assertIn(b'comingBack', full[0])
                    off = providers.resolve(preset, disable=['selection'])
                    stock = prepare(off)
                    self.assertNotIn(ACTIVE, off.hooks)
                    self.assertNotIn(RESET, off.hooks)
                    self.assertNotIn(b'comingBack', stock[0])
                    self.assertEqual(stock[1:], full[1:])

                    port = providers.resolve(preset, overrides=[PORT])
                    fixes, patch, screen = prepare(port)
                    self.assertEqual(port.hooks, {**off.hooks, RESET: [PORT]})
                    self.assertEqual((fixes, patch), stock[:2])
                    self.assertEqual(screen.count(b'"worldselectionfix"'), 1)
                    self.assertEqual(screen.replace(b'"worldselectionfix", ', b''), stock[2])
                    module, = port.modules
                    self.assertEqual(module.initialization, ('constructor',))
                    self.assertFalse(module.jni or module.java or module.edits or module.resources)
                    self.assertEqual(prepare(providers.resolve(preset)), full)

    def test_selection_without_libfixes(self):
        plan = providers.resolve(disable=set(native.FEATURES) - {'selection'}, overrides=[PORT])
        self.assertEqual(plan.libraries, ['display', 'worldselectionfix', 'lan', 'drawfix', 'exportworld'])

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_installed_hook_preserves_menu(self):
        module, = providers.resolve(overrides=[PORT]).modules
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # The harness supplies the loader and logging stubs itself.
            (root / 'android').mkdir()
            (root / 'android/log.h').touch()
            (root / 'dlfcn.h').touch()
            exe = root / 'selection'
            subprocess.run(['cc', '-std=c11', '-I', root, '-I', module.sources[0].parent,
                            Path(__file__).with_name('selection.c'), '-o', exe], check=True)
            subprocess.run([exe], check=True, timeout=5)
