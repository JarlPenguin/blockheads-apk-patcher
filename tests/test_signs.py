import tempfile
import unittest
from pathlib import Path

from patching import edits, native, profile, providers


class SignTests(unittest.TestCase):
    def test_sign_ownership_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = None
            for name in ('moyai', 'stock', 'jarlpenguin', 'moyai'):
                plan = providers.resolve(overrides=['signs=' + name])
                _, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(f for f in sources if f.name == 'fixes.c').read_bytes()
                screen = next(f for f in java if f.name == 'Screen.java').read_bytes()
                self.assertEqual(b'FIX("signs"' in fixes, name == 'moyai')
                self.assertEqual(b'prompt_changed' in fixes, name == 'moyai')
                self.assertEqual(screen.count(b'"signfix"'), int(name == 'jarlpenguin'))
                for target in ('UIManager.displaySignUIForSign:', 'BlockTextPromptAlertView.text',
                               'BlockTextPromptAlertView.textViewDidChange:'):
                    self.assertEqual(plan.hooks.get(target, []),
                                     [] if name == 'stock' else ['signs=' + name])
                if name == 'moyai':
                    if control is None:
                        control = fixes, screen
                    self.assertEqual(control, (fixes, screen))

    def test_signs_without_other_hooks(self):
        plan = providers.resolve(disable=[f for f in native.FEATURES if f != 'signs'],
                                 overrides=['signs=jarlpenguin'])
        self.assertEqual(plan.libraries, ['display', 'signfix', 'lan', 'drawfix', 'exportworld'])
        self.assertEqual(plan.modules[0].initialization, ('constructor',))
        self.assertEqual(plan.modules[0].jni, ('com/apportable/ui/TextView.signfixIsCreatingSign()Z',))

    def test_editor_edits(self):
        plan = providers.resolve('candidate', overrides=['signs=jarlpenguin'])
        declaration, editor = plan.modules[0].edits
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'smali/com/apportable/ui/TextView.smali'
            path.parent.mkdir(parents=True)
            path.write_bytes(declaration.before.read_bytes() + b'.end method\n\n' +
                             editor.before.read_bytes())
            edits.apply(Path(tmp), plan.modules)
            text = path.read_text()
            self.assertEqual(text.count('private static native signfixIsCreatingSign()Z'), 1)
            self.assertEqual(text.count('->signfixIsCreatingSign()Z'), 1)
            self.assertNotIn('loadLibrary', text)
            self.assertIn('.catch Ljava/lang/UnsatisfiedLinkError;', text)
            guard = text.index('if-eqz v1, :cond_0')
            for method in ('setGravity', 'setLinearText', 'setSubpixelText', 'setPadding'):
                self.assertGreater(text.index('->' + method), guard)
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                edits.apply(Path(tmp), plan.modules)
