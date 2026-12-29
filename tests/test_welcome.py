import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import edits, profile, providers


PORT = 'welcome=jarlpenguin'
VIEW = 'GameView.viewServerWelcomeMessage:customRules:allowEdit:'


class WelcomeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_replacement_and_rollback(self):
        def prepare(plan):
            diff, sources, java = profile.prepare(self.root, plan.enabled, plan.libraries)
            fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
            screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
            return fixes, diff.read_bytes(), screen

        for preset in ('split', 'candidate'):
            control = providers.resolve(preset)
            full = prepare(control)
            self.assertEqual(control.hooks[VIEW], ['welcome=moyai'])
            self.assertIn(b'origWelcome', full[0])
            self.assertIn(b'Screen;->typed(', full[1])
            self.assertIn(b'Screen;->shown(', full[1])
            off = providers.resolve(preset, disable=['welcome'])
            stock = prepare(off)
            self.assertNotIn(VIEW, off.hooks)
            plan = providers.resolve(preset, overrides=[PORT])
            fixes, diff, screen = prepare(plan)
            self.assertEqual((fixes, diff), stock[:2])
            self.assertNotIn(b'origWelcome', fixes)
            self.assertEqual(screen.count(b'"welcomefix"'), 1)
            module, = plan.modules
            self.assertEqual(module.initialization, ('constructor',))
            self.assertFalse(module.jni)
            for hook in (VIEW, 'NSString.stringByReplacingOccurrencesOfString:withString:',
                         'NSString.componentsSeparatedByCharactersInSet:'):
                self.assertEqual(plan.hooks[hook], [PORT])
            self.assertEqual(prepare(providers.resolve(preset)), full)

    def test_editor_and_display_edits(self):
        plan = providers.resolve(overrides=[PORT])
        for change in plan.modules[0].edits:
            path = self.root / change.target
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('ab') as f:
                f.write(change.before.read_bytes())
        edits.apply(self.root, plan.modules)
        view = (self.root / (providers.WEBVIEW + '.smali')).read_text()
        done = (self.root / (providers.WEBVIEW + '$4.smali')).read_text()
        # Seed the editor before replacing the page content. The old second
        # setText after loadDataWithBaseURL would overwrite it with HTML.
        self.assertEqual(view.count('->setText('), 1)
        steps = ['->wmExtractMessage(', 'if-eqz v0, :cond_3', '->setText(',
                 '->wmWrapForDisplay(', 'iput-object v0, p0, Lcom/', ':cond_3\n    iget-object',
                 '->loadDataWithBaseURL(']
        pos = 0
        for step in steps:
            pos = view.index(step, pos) + len(step)
        self.assertLess(done.index('->getText('), done.index('->wmWrapForDisplay('))
        self.assertNotIn('->nativeSetWelcomeMessage(', done)
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            edits.apply(self.root, plan.modules)

    @unittest.skipUnless(all(shutil.which(t) for t in ('smali', 'enjarify', 'java', 'javac')),
                         'welcome helper execution needs smali, enjarify and a JDK')
    def test_message_cycles(self):
        # Both smali helpers use only java.lang. Assemble them in isolation,
        # then run the resulting DEX methods on the host JVM via Enjarify.
        helpers = (providers.WELCOME / 'helpers.after.txt').read_bytes()
        (self.root / 'Welcome.smali').write_bytes(
            b'.class public LWelcome;\n.super Ljava/lang/Object;\n' + helpers)
        test = Path(__file__).resolve().with_name('welcome') / 'WelcomeTest.java'
        for command in (['smali', 'assemble', 'Welcome.smali', '-o', 'welcome.dex'],
                        ['enjarify', 'welcome.dex', '-o', 'welcome.jar'],
                        ['javac', '-encoding', 'UTF-8', '-cp', 'welcome.jar', '-d', '.', test],
                        ['java', '-cp', os.pathsep.join(('.', 'welcome.jar')), 'WelcomeTest']):
            subprocess.run(command, cwd=self.root, check=True, timeout=30, stdout=subprocess.PIPE)
