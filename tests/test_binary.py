import tempfile
import unittest
from pathlib import Path

from patching import binary


class BinaryTests(unittest.TestCase):
    def test_original_table(self):
        binary.verify()

    def test_selection_and_validation_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            libs = Path(tmp)
            # Sparse stand-ins for the four libraries. Directory and credit share a file.
            for group in binary.GROUPS.values():
                for name, offset, old, _ in group:
                    path = libs / name
                    path.touch()
                    with path.open('r+b') as f:
                        f.seek(offset)
                        f.write(bytes.fromhex(old))
            tls = libs / 'libSecurity.so'
            original = tls.read_bytes()
            tls.write_bytes(b'')
            with self.assertRaisesRegex(ValueError, 'tls:'):
                binary.apply(libs, set(binary.FEATURES))
            tls.write_bytes(original)
            for feature in binary.FEATURES:
                # Each group should still be untouched before its own turn.
                binary.apply(libs, {feature})
                for name, offset, _, new in binary.GROUPS[feature]:
                    with (libs / name).open('rb') as f:
                        f.seek(offset)
                        self.assertEqual(f.read(len(new) // 2), bytes.fromhex(new))
