import re
import unittest

from patching import native


class NativeTests(unittest.TestCase):
    def test_upstream_equivalence(self):
        native.verify()
        self.assertEqual(native.compose(set(native.FEATURES)), native.ORIGINAL.read_bytes())

    def test_each_feature_is_self_contained(self):
        hooks = ('more games', 'music', 'sounds', 'privacy', 'selection',
                 'links', 'e-mail', 'paint', 'signs', 'welcome')
        for name, hook in zip(native.FEATURES, hooks, strict=True):
            with self.subTest(feature=name):
                source = native.compose({name})
                self.assertEqual(re.findall(rb'FIX\("([^"]+)"', source), [hook.encode()])
                self.assertEqual(b'VerdeHandleURI' in source, name == 'join-link')
                self.assertEqual(b'libEGL.so' in source, name == 'paint')
                self.assertNotIn(b'FIX("' + hook.encode() + b'"', native.compose(set(native.FEATURES) - {name}))
