import tempfile
import unittest
from pathlib import Path

from patching import edits
from patching.providers import Provider


class CheckedEdits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = 'smali/example/Test.smali'
        self.path = self.root / self.target
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b'abc abc xyz')

    def edit(self, before, after):
        paths = []
        for text in (before, after):
            path = self.root / ('input-' + text.hex())
            path.write_bytes(text)
            paths.append(path)
        return edits.Edit(self.target, *paths)

    def apply(self, *changes, resources=()):
        edits.apply(self.root, [Provider('example', 'test', edits=changes, resources=resources)])

    def test_spans_use_one_intermediate(self):
        self.apply(self.edit(b'abc a', b'xyz'), self.edit(b'xyz', b'Z'))
        self.assertEqual(self.path.read_bytes(), b'xyzbc Z')

    def test_missing_ambiguous_and_overlapping_context_never_writes(self):
        for anchor in (b'missing', b'', b'abc', b'c xy'):
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                self.apply(self.edit(b'xyz', b'X'), self.edit(anchor, b'Y'))
            self.assertEqual(self.path.read_bytes(), b'abc abc xyz')
        self.path.write_bytes(b'aaa')
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.apply(self.edit(b'aa', b'b'))

    def test_duplicate_method_and_local_label(self):
        method = b'.method public name()V\n    :done\n.end method\n'
        self.path.write_bytes(method)
        for replacement in (method * 2, method.replace(b':done', b':done\n    :done')):
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                self.apply(self.edit(method, replacement))
        self.apply(self.edit(method, method + method.replace(b'name', b'other')))

    def test_switch_references_are_not_label_definitions(self):
        edits.check_content(self.target, b'.method public choose()V\n    :case_0\n    :table\n'
                            b'    .packed-switch 0x0\n        :case_0\n        :case_0\n'
                            b'    .end packed-switch\n.end method\n')

    def test_resource_collisions_and_xml_preflight(self):
        source = self.root / 'input.xml'
        resource = edits.Resource('res/values/test.xml', source)
        target = self.root / resource.target
        for xml in ('<resources>', '<resources><string name="a"/><string name="a"/></resources>'):
            source.write_text(xml)
            with self.assertRaises(ValueError):
                self.apply(self.edit(b'xyz', b'Z'), resources=(resource,))
            self.assertEqual(self.path.read_bytes(), b'abc abc xyz')
            self.assertFalse(target.exists())
        source.write_text('<resources/>')
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.apply(resources=(resource, resource))
        self.apply(resources=(resource,))
        self.assertEqual(target.read_bytes(), source.read_bytes())
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.apply(resources=(resource,))
        with self.assertRaises(ValueError):
            self.apply(resources=(edits.Resource('res/../input.xml', source),))
