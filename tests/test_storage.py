import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import edits, providers


PORT = 'storage=jarlpenguin'


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = providers.resolve(overrides=[PORT])
        self.module, = self.plan.modules
        for change in self.module.edits:
            path = self.root / change.target
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('ab') as f:
                f.write(change.before.read_bytes())
        self.activity = self.root / 'smali/com/apportable/activity/VerdeActivity.smali'
        self.splash = self.root / 'smali/com/apportable/Lifecycle$1.smali'

    def test_opt_in_only(self):
        self.assertFalse(self.module.library or self.module.java or self.module.jni)
        self.assertEqual(self.plan.hooks['Lifecycle$1.run()V'], [PORT])
        self.assertEqual(self.plan.hooks['VerdeActivity.onRequestPermissionsResult(I[Ljava/lang/String;[I)V'],
                         [PORT])
        for preset in ('split', 'candidate'):
            base = providers.resolve(preset)
            self.assertEqual(base.providers['storage'], 'stock')
            self.assertEqual(base, providers.resolve(preset, disable=['storage']))
            self.assertEqual(base, providers.resolve(preset, overrides=['storage=stock']))
        with self.assertRaises(ValueError):
            providers.resolve('upstream', overrides=[PORT])

    def test_startup_and_callbacks(self):
        before = self.activity.read_text()
        self.assertEqual(before.count('->startGame('), 3)
        self.assertIn('apportable.expansion.main.version', before)
        edits.apply(self.root, self.plan.modules)
        activity = self.activity.read_text()
        self.assertEqual(activity.count('->checkLicense()V'), 1)
        self.assertEqual(activity.count('->startGame('), 1)
        self.assertNotIn('m_savedInstanceState', activity)
        boot, helper = activity.split('.method public maybeRequestStoragePermission()V')
        self.assertLess(boot.index('->checkLicense()V'), boot.index('->startGame('))
        self.assertNotIn('WRITE_EXTERNAL_STORAGE', boot)
        self.assertNotIn('requestPermissions(', boot)
        self.assertNotIn('->RELEASE:', boot)
        self.assertEqual(helper.count('->requestPermissions('), 1)
        self.assertIn('0x7f8d1e5', helper)
        splash = self.splash.read_text()
        self.assertLess(splash.index('->hide('), splash.index('->maybeRequestStoragePermission()V'))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            edits.apply(self.root, self.plan.modules)

    def test_mismatched_activity_leaves_splash_untouched(self):
        before = self.splash.read_bytes()
        self.activity.write_bytes(self.activity.read_bytes().replace(b'6.0.1', b'7.0'))
        with self.assertRaisesRegex(ValueError, 'startup.before'):
            edits.apply(self.root, self.plan.modules)
        self.assertEqual(self.splash.read_bytes(), before)

    @unittest.skipUnless(all(shutil.which(t) for t in ('smali', 'enjarify', 'java', 'javac')),
                         'storage execution needs smali, enjarify and a JDK')
    def test_focus_and_permission_requests(self):
        edits.apply(self.root, self.plan.modules)
        activity = self.activity.read_text()
        # Assemble the request and runnable together. Redirect platform calls
        # to the host double, retaining the smali control flow and fields.
        helper = re.search(r'(?s)\.method public maybeRequestStoragePermission.*?\.end method',
                           activity).group()
        code = (providers.STORAGE / 'field.after.txt').read_text() + helper + '\n' + self.splash.read_text()
        code = code.replace('Lcom/apportable/activity/VerdeActivity;', 'LStorage;')
        code = re.sub(r'L(?:android|com/apportable)/[^;]+;', 'LStorageTest;', code)
        (self.root / 'Storage.smali').write_text(
            '.class public LStorage;\n.super LStorageTest;\n'
            '.method public constructor <init>()V\n    .locals 0\n'
            '    invoke-direct {p0}, LStorageTest;-><init>()V\n'
            '    return-void\n.end method\n' + code)
        test = Path(__file__).resolve().with_name('storage') / 'StorageTest.java'
        for command in (['smali', 'assemble', 'Storage.smali', '-o', 'storage.dex'],
                        ['enjarify', 'storage.dex', '-o', 'storage.jar'],
                        ['javac', '-cp', 'storage.jar', '-d', '.', test],
                        ['java', '-ea', '-cp', os.pathsep.join(('.', 'storage.jar')), 'StorageTest']):
            subprocess.run(command, cwd=self.root, check=True, timeout=30, stdout=subprocess.PIPE)
