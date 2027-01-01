import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import profile


TEST_DIR = Path(__file__).with_name('compact_menu')
SOURCE_DIR = profile.PATCHES / 'integration/compact-menu'


class CompactMenuTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_frame_layout_and_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'compact_menu'
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-I', TEST_DIR, '-I', SOURCE_DIR,
                            TEST_DIR / 'test.c', '-o', exe], check=True, timeout=30)
            subprocess.run([exe], check=True, timeout=5)
