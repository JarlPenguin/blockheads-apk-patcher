import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import edits, providers


PORT = 'splash=jarlpenguin'
SPLASH = 'smali/com/apportable/app/SplashScreen.smali'
ACTIVITY = 'smali/com/apportable/activity/VerdeActivity.smali'


def stock_splash(module):
    parts = {e.before.name: e.before.read_text(encoding='utf-8')
             for e in module.edits if e.target == SPLASH}
    return (
        '.class public Lcom/apportable/app/SplashScreen;\n.super Ljava/lang/Object;\n\n'
        + parts['fields.before.txt'] + '\n' + parts['letterbox.before.txt']
        + '    .locals 1\n    const/4 v0, 0x0\n    return-object v0\n.end method\n\n'
        + parts['select.before.txt'] + '\n'
        '.method public static hide(Landroid/widget/FrameLayout;)V\n'
        '    .locals 1\n    const/4 v0, 0x0\n    if-nez p0, :cond_0\n'
        '    :goto_0\n    return-void\n    :cond_0\n'
        + parts['hide.before.txt'] + '\n' + parts['reselect.before.txt']
        + '    .locals 15\n    const/4 v0, 0x0\n    const/4 v2, 0x1\n'
        '    const/4 v3, 0x0\n    const/16 v5, 0x200\n    const/16 v6, 0x100\n'
        '    const/high16 v7, 0x44000000\n    const/high16 v8, 0x44800000\n    const/4 v9, 0x0\n'
        + parts['show.before.txt'] + '\n'
        '    :cond_14\n    :goto_5\n    return-void\n    :cond_17\n    goto :goto_5\n.end method\n'
    )


def stock_activity(module):
    anchor = next(e.before.read_text(encoding='utf-8') for e in module.edits if e.target == ACTIVITY)
    return (
        '.class public Lcom/apportable/activity/VerdeActivity;\n.super Landroid/app/Activity;\n'
        '.field private mLibraryLoader:Lcom/apportable/activity/BackgroundLibraryLoader;\n\n'
        '.method public onConfigurationChanged(Landroid/content/res/Configuration;)V\n'
        '    .locals 2\n    .prologue\n' + anchor + '\n'
        '    invoke-virtual {v0}, Lcom/apportable/activity/BackgroundLibraryLoader;->isLoaded()Z\n'
        '    move-result v0\n    if-eqz v0, :cond_0\n'
        '    new-instance v0, Lcom/apportable/activity/VerdeActivity$13;\n'
        '    invoke-direct {v0, p0, p1}, Lcom/apportable/activity/VerdeActivity$13;-><init>'
        '(Lcom/apportable/activity/VerdeActivity;Landroid/content/res/Configuration;)V\n'
        '    const/4 v1, 0x1\n    invoke-virtual {p0, v0, v1}, '
        'Lcom/apportable/activity/VerdeActivity;->runOnThread(Ljava/lang/Runnable;I)V\n'
        '    :cond_0\n    return-void\n.end method\n'
    )


class SplashTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = providers.resolve(overrides=[PORT])
        self.module, = self.plan.modules
        self.splash = self.root / SPLASH
        self.activity = self.root / ACTIVITY
        self.splash.parent.mkdir(parents=True, exist_ok=True)
        self.activity.parent.mkdir(parents=True, exist_ok=True)
        self.splash.write_text(stock_splash(self.module), encoding='utf-8')
        self.activity.write_text(stock_activity(self.module), encoding='utf-8')

    def test_opt_in_and_rollback(self):
        self.assertFalse(self.module.library or self.module.sources or self.module.java
                         or self.module.jni or self.module.resources or self.module.arm_words)
        before = (self.splash.read_bytes(), self.activity.read_bytes())
        for preset in ('split', 'candidate'):
            stock = providers.resolve(preset)
            self.assertEqual(stock.providers['splash'], 'stock')
            self.assertEqual(stock, providers.resolve(preset, disable=['splash']))
            self.assertEqual(stock, providers.resolve(preset, overrides=['splash=stock']))
            edits.apply(self.root, stock.modules)
            self.assertEqual((self.splash.read_bytes(), self.activity.read_bytes()), before)
        with self.assertRaises(ValueError):
            providers.resolve('upstream', overrides=[PORT])
        with self.assertRaises(ValueError):
            providers.resolve(overrides=['splash=moyai'])

    def test_checked_edits_anchors_labels_and_assembly(self):
        before_s = self.splash.read_text(encoding='utf-8')
        before_a = self.activity.read_text(encoding='utf-8')
        edits.apply(self.root, self.plan.modules)
        splash = self.splash.read_text(encoding='utf-8')
        activity = self.activity.read_text(encoding='utf-8')
        for field in ('sChosen:Ljava/lang/String;', 'sImageView:Landroid/widget/ImageView;'):
            self.assertEqual(splash.count(f'.field private static {field}'), 1)
        self.assertEqual(splash.count('applyLetterbox(Landroid/widget/ImageView;Landroid/graphics/Bitmap;Landroid/graphics/Paint;FF)V'), 3)
        self.assertNotIn('sChosen', splash.split('.method public static hide(')[1].split('.end method')[0])
        show = splash.split('.method public static show(Landroid/widget/FrameLayout;)V')[1]
        self.assertIn('if-eqz v2, :cond_17', show)
        self.assertIn('goto/16 :goto_5', show)
        self.assertNotIn('Bitmap;->createBitmap', show)
        on_cfg = activity.split('.method public onConfigurationChanged(Landroid/content/res/Configuration;)V')[1]
        self.assertLess(on_cfg.index('invoke-super {p0, p1}'), on_cfg.index('SplashScreen;->reselect()V'))
        self.assertLess(on_cfg.index('SplashScreen;->reselect()V'), on_cfg.index('mLibraryLoader'))
        self.assertIn('.locals 2', on_cfg)
        for edit in self.module.edits:
            after = edit.after.read_text(encoding='utf-8')
            for forbidden in ('naturalLandscape', 'SplashScreen$1', 'isLandscapeDevice', 'TABLET',
                              'OrientationEventListener', 'setRequestedOrientation', 'AndroidManifest'):
                self.assertNotIn(forbidden, after)
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            edits.apply(self.root, self.plan.modules)
        self.splash.write_text(before_s, encoding='utf-8')
        self.activity.write_text(before_a.replace('onConfigurationChanged', 'other'), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'activity.before'):
            edits.apply(self.root, self.plan.modules)
        self.assertEqual(self.splash.read_text(encoding='utf-8'), before_s)
        self.activity.write_text(before_a, encoding='utf-8')
        dup = before_s + '\n' + (providers.SPLASH / 'hide.before.txt').read_text(encoding='utf-8')
        self.splash.write_text(dup, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            edits.apply(self.root, self.plan.modules)
        self.assertEqual(self.activity.read_text(encoding='utf-8'), before_a)
        smali = shutil.which('smali')
        if smali:
            self.splash.write_text(splash, encoding='utf-8')
            self.activity.write_text(activity, encoding='utf-8')
            for path, out in ((self.splash, 'splash.dex'), (self.activity, 'activity.dex')):
                subprocess.run([smali, 'assemble', str(path), '-o', str(self.root / out)],
                               check=True, timeout=30, capture_output=True)
                self.assertTrue((self.root / out).is_file())

    @unittest.skipUnless(all(shutil.which(t) for t in ('smali', 'enjarify', 'java', 'javac')),
                         'splash selector execution needs smali, enjarify and a JDK')
    def test_selector_behavior(self):
        code = ((providers.SPLASH / 'fields.after.txt').read_text(encoding='utf-8') + '\n'
                + (providers.SPLASH / 'select.after.txt').read_text(encoding='utf-8'))
        code = code.replace('Lcom/apportable/app/SplashScreen;->getAsset(', 'LSplashTest;->getAsset(')
        code = code.replace('Lcom/apportable/app/SplashScreen;', 'LSplash;')
        code = re.sub(r'L(?:android|com/apportable)/[^;]+;', 'LSplashTest;', code)
        (self.root / 'Splash.smali').write_text(
            '.class public LSplash;\n.super Ljava/lang/Object;\n\n' + code, encoding='utf-8')
        test = Path(__file__).resolve().with_name('splash') / 'SplashTest.java'
        for command in (['smali', 'assemble', 'Splash.smali', '-o', 'splash.dex'],
                        ['enjarify', 'splash.dex', '-o', 'splash.jar'],
                        ['javac', '-cp', 'splash.jar', '-d', '.', test],
                        ['java', '-ea', '-cp', os.pathsep.join(('.', 'splash.jar')), 'SplashTest']):
            subprocess.run(command, cwd=self.root, check=True, timeout=30, stdout=subprocess.PIPE)
