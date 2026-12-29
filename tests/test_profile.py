import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build_split as build
from patching import native, profile


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_complete_build_inputs(self):
        diff, sources, java = profile.prepare(self.root, set(profile.FEATURES))
        self.assertEqual(diff.read_bytes(), (profile.PATCHES / 'game.patch').read_bytes())
        for generated, original in [(sources, profile.PATCHES.glob('*.c')),
                                    (java, (profile.ROOT / 'export').rglob('*.java'))]:
            self.assertEqual({p.name: p.read_bytes() for p in generated},
                             {p.name: p.read_bytes() for p in original})

    def test_load_order_and_cross_language_selection(self):
        for disabled in profile.FEATURES:
            with self.subTest(disabled=disabled):
                enabled = set(profile.FEATURES) - {disabled}
                diff, sources, java = profile.prepare(self.root, enabled)
                selected = [p.stem for p in sources]
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                loader = ', '.join(f'"{name}"' for name in selected)
                self.assertIn(('new String[] {' + loader + '}').encode(), screen)
                self.assertEqual(b'cover(a.getWindow())' in screen, 'display' in enabled)
                self.assertIn(b'game = a;', screen)
                names = {p.stem for p in java}
                self.assertEqual('Lan' in names, 'lan' in enabled)
                self.assertEqual('ExportActivity' in names, 'export' in enabled)
                self.assertEqual('exportworld' in selected, 'export' in enabled)
                self.assertEqual('display' in selected, 'display' in enabled)
                self.assertEqual('lan' in selected, 'lan' in enabled)
                self.assertEqual('drawfix' in selected, 'drawfix' in enabled)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                self.assertEqual(b'VerdeHandleURI' in fixes, b'+                <data android:scheme="blockheads"' in diff.read_bytes())
                self.assertEqual(b'viewServerWelcomeMessage:' in fixes, b'Screen;->typed(' in diff.read_bytes())

    def test_reusing_output_after_disabling_all_hooks(self):
        profile.prepare(self.root, set(native.FEATURES))
        _, sources, java = profile.prepare(self.root, set())
        self.assertEqual(sources, [])
        self.assertFalse((self.root / 'selected/fixes.c').exists())
        self.assertEqual([p.name for p in java], ['Screen.java'])
        self.assertIn(b'new String[] {}', java[0].read_bytes())

    def test_binary_only_selection_invalidates_apk_cache(self):
        args = SimpleNamespace(java=self.root, apk=self.root / 'original.apk', build=self.root,
                               prefer64=False, profile='split')
        args.apk.touch()
        (self.root / 'toolchains/llvm/prebuilt/host').mkdir(parents=True)
        diff, sources, _ = profile.prepare(self.root, set())
        with patch.object(build, 'NDK', self.root), patch.object(build, 'run'), \
                patch.object(build.binary, 'apply') as apply:
            build.patch_game(args, diff, sources, set()).touch()
            build.patch_game(args, diff, sources, set())
            self.assertEqual(apply.call_count, 1)
            build.patch_game(args, diff, sources, {'fonts'})
            self.assertEqual(apply.call_count, 2)
            self.assertEqual(apply.call_args.args[1], {'fonts'})

    def test_cli_rejects_invalid_selections_before_sdk_setup(self):
        for options, message in [(['--disable', 'bogus'], 'unknown patches'),
                                 (['--profile', 'upstream', '--disable', 'lan'], 'requires the split profile')]:
            result = subprocess.run([sys.executable, '-B', build.__file__, *options],
                                    cwd=self.root, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn(message, result.stderr)
