"""Exercise git apply on the exact original lines available in game.patch."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import smali


def fixture():
    # A separate parser from the composer. Unknown lines can be arbitrary since
    # git only checks context and removals, but their positions must be correct.
    files = {}
    for section in smali.ORIGINAL.read_bytes().split(b'diff --git ')[1:]:
        if b'--- /dev/null' in section:
            continue
        name = section.split()[0][2:].decode()
        lines = []
        for hunk in re.split(rb'^@@ -', section, flags=re.M)[1:]:
            title, *body = hunk.splitlines(keepends=True)
            start, count = map(int, title.split()[0].split(b','))
            lines.extend([b'# unchanged\n'] * (start - 1 - len(lines)))
            lines.extend(line[1:] for line in body if line.startswith((b' ', b'-')))
            if len(lines) != start - 1 + count:
                raise ValueError(f'Unexpected context in {name}')
        files[name] = b''.join(lines)
    return files


def apply(patch):
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp).resolve()
        for name, data in fixture().items():
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        subprocess.run(['git', '-c', 'core.autocrlf=false', 'apply', '--whitespace=nowarn', '-'],
                       input=patch, cwd=tree, check=True,
                       env={**os.environ, 'GIT_CEILING_DIRECTORIES': str(tree.parent)})
        return {p.relative_to(tree).as_posix(): p.read_bytes() for p in tree.rglob('*') if p.is_file()}


class SmaliTests(unittest.TestCase):
    def test_full_profile(self):
        smali.verify()
        original = smali.ORIGINAL.read_bytes()
        combined = smali.compose(set(smali.FEATURES))
        self.assertEqual(combined, original)
        self.assertEqual(apply(combined), apply(original))

    def test_independent_changes(self):
        all_features = set(smali.FEATURES)
        for enabled in [set(), *({f} for f in all_features), *(all_features - {f} for f in all_features)]:
            with self.subTest(enabled=sorted(enabled)):
                files = apply(smali.compose(enabled))
                manifest = files['AndroidManifest.xml']
                activity = files['smali/com/apportable/activity/VerdeActivity.smali']
                self.assertIn(b'android:multiArch="true"', manifest)
                self.assertIn(b'Screen;->start(', activity)
                for feature, attr in smali.ATTRIBUTES.items():
                    self.assertEqual(attr.encode() in manifest, feature in enabled)
                self.assertEqual(b'android:scheme="blockheads"' in manifest, 'join-link' in enabled)
                self.assertEqual(b'android:screenOrientation="portrait"' in manifest, 'display' not in enabled)
                self.assertEqual(b'moyai.ExportActivity' in manifest, 'export' in enabled)
                self.assertEqual('res/xml/shortcuts.xml' in files, 'export' in enabled)
                self.assertEqual('res/drawable-anydpi-v26/icon.xml' in files, 'adaptive-icon' in enabled)
                self.assertEqual(b'onBackPressed()V' in activity, 'back-button' in enabled)
                self.assertEqual(b'Screen;->height()I' in activity, 'display' in enabled)
                self.assertEqual(b'Display;->getHeight()I' in activity, 'display' not in enabled)
                self.assertEqual(b'Thread;->interrupt()V' in activity, 'pause' not in enabled)
                view = files['smali_classes3/com/noodlecake/noodlewebview/BlockheadsWebView.smali']
                self.assertEqual(view.count(b'Screen;->page('), 2 if 'webview-insets' in enabled else 0)
                self.assertEqual(b'Screen;->typed(' in view, 'welcome' in enabled)
                gl = files['smali/com/apportable/gl/GLSurfaceView.smali']
                self.assertEqual(b'public mHaveEglSurface' in gl, 'startup-gl' in enabled)
                self.assertEqual(b'->wait(J)' in gl, 'gl-wait' in enabled)
