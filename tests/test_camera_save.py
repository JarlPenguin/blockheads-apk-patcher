import hashlib
import os
import runpy
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path

from patching import binary, providers


LIB = 'libApplication.so'


class CameraSaveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / LIB
        self.module, = providers.resolve(overrides=['camera-save=jarlpenguin']).modules

    def test_original_patch_parity(self):
        # Ordered (offset, original, replacement) words from the reviewed
        # 1.7.6 table before conversion to assembly. No NDK or APK needed.
        rows = list(binary.arm_words(self.module))
        self.assertEqual(len(rows), 54)
        data = b''.join(at.to_bytes(4, 'little') + bytes.fromhex(old + new)
                        for _, at, old, new in rows)
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '61433f59b16d64969c0a762fd4d45b1224ccc2028b48de0f225ebd1d6131f953')

    def test_assembly(self):
        (_, table), = self.module.arm_words
        generator = runpy.run_path(str(table.with_name('generate.py')))
        ndk = generator['NDK']
        if not ndk.exists() and not os.getenv('ANDROID_NDK_HOME'):
            self.skipTest('requires deps/ndk or ANDROID_NDK_HOME')
        image = generator['assemble'](ndk)
        self.assertEqual(generator['render'](image).encode('ascii'), table.read_bytes())

    def test_assembly_bounds(self):
        (_, table), = self.module.arm_words
        render = runpy.run_path(str(table.with_name('generate.py')))['render']
        rows = list(binary.arm_words(self.module))
        image = bytearray(rows[-1][1] + 4)
        for _, at, _, new in rows:
            image[at:at + 4] = bytes.fromhex(new)
        for at, word, error in [(0x2565d0, '01000000', 'layout'),   # stock branch
                                (0x5c3630, '00000000', 'Missing'),  # direct call
                                (len(image), '01000000', 'after')]:
            with self.subTest(at=hex(at)), self.assertRaisesRegex(ValueError, error):
                changed = image.copy()
                changed[at:at + 4] = bytes.fromhex(word)
                render(changed)

    def test_checked_instructions(self):
        self.assertEqual(providers.resolve(), providers.resolve(disable=['camera-save']))
        self.assertFalse(self.module.library or self.module.java or self.module.jni)
        words = list(binary.arm_words(self.module))
        with self.lib.open('wb') as f:
            for name, at, before, after in words:
                self.assertEqual(name, LIB)
                f.seek(at)
                f.write(bytes.fromhex(before))
        original = self.lib.read_bytes()
        self.lib.write_bytes(original[:-1])
        with self.assertRaisesRegex(ValueError, 'camera-save: unexpected bytes'):
            binary.apply(self.root, set(), [self.module])
        self.assertEqual(self.lib.read_bytes(), original[:-1])
        self.lib.write_bytes(original)
        binary.apply(self.root, set(), [self.module])
        result = self.lib.read_bytes()
        self.assertEqual(len(result), len(original))
        for _, at, _, after in words:
            self.assertEqual(result[at:at + 4], bytes.fromhex(after))

    def test_bad_input_and_overlap_are_atomic(self):
        source = self.root / 'test.txt'
        original = bytes(8)
        self.lib.write_bytes(original)
        for name, row in [('../libGame.so', '0 00000000 00000001'), (LIB, '# empty'),
                          (LIB, '0 00 01'), (LIB, '2 00000000 00000001'),
                          (LIB, '0 00000000 00000001\n0 00000001 00000002')]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                source.write_text(row)
                module = replace(self.module, arm_words=((name, source),))
                binary.apply(self.root, set(), [module])
            self.assertEqual(self.lib.read_bytes(), original)

    @unittest.skipUnless(os.getenv('CAMERA_GAME_APK'), 'optional ARM replay with original 1.7.6 APK')
    def test_arm_camera(self):
        with zipfile.ZipFile(os.environ['CAMERA_GAME_APK']) as apk:
            stock = apk.read('lib/armeabi-v7a/' + LIB)
        self.assertEqual(hashlib.sha256(stock).hexdigest(),
                         '733d821027d69de329d0ba171df2e6013d612edf5a4d327badd001acc30b94c7')
        self.lib.write_bytes(stock)
        binary.apply(self.root, set(), [self.module])
        replay = runpy.run_path(str(Path(__file__).with_name('camera') / 'replay.py'))['replay']
        replay(stock, False)
        replay(self.lib.read_bytes(), True)
