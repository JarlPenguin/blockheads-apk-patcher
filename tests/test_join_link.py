import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from patching import edits, native, profile, providers


PORT = 'join-link=jarlpenguin'
ANDROID = '{http://schemas.android.com/apk/res/android}'
DRAW_FRAME = 'EvolutionViewController.drawFrame'
URI = 'VerdeHandleURI'
DELAYED_OPEN = 'GameView.delayedOpenURLIfNeeded'


class JoinLinkTests(unittest.TestCase):
    def test_replacement_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
                screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
                return fixes, patch.read_bytes(), screen

            for preset in ('split', 'candidate'):
                with self.subTest(preset=preset):
                    control = providers.resolve(preset)
                    full = prepare(control)
                    self.assertEqual(control.hooks[DRAW_FRAME], ['display=moyai', 'join-link=moyai'])
                    self.assertEqual(control.hooks[URI], ['join-link=moyai'])
                    self.assertIn(b'origLink', full[0])
                    self.assertIn(b'android:scheme="blockheads"', full[1])
                    off = providers.resolve(preset, disable=['join-link'])
                    stock = prepare(off)
                    self.assertEqual(off.hooks[DRAW_FRAME], ['display=moyai'])
                    for hook in (URI, DELAYED_OPEN):
                        self.assertNotIn(hook, off.hooks)
                    self.assertNotIn(b'origLink', stock[0])
                    self.assertNotIn(b'android:scheme="blockheads"', stock[1])
                    port = providers.resolve(preset, overrides=[PORT])
                    fixes, patch, screen = prepare(port)
                    self.assertEqual(port.hooks, {
                        **off.hooks,
                        URI: [PORT], DELAYED_OPEN: [PORT],
                    })
                    self.assertEqual((fixes, patch), stock[:2])
                    self.assertEqual(screen.count(b'"joinlinkfix"'), 1)
                    self.assertEqual(screen.replace(b'"joinlinkfix", ', b''), stock[2])
                    module, = port.modules
                    self.assertEqual(module.initialization, ('constructor',))
                    self.assertFalse(module.jni or module.java or module.resources or module.arm_words)
                    self.assertEqual(prepare(providers.resolve(preset)), full)

    def test_loader_without_libfixes_or_lan(self):
        only = providers.resolve(disable=set(native.FEATURES) - {'join-link'}, overrides=[PORT])
        self.assertEqual(only.libraries, ['display', 'joinlinkfix', 'lan', 'drawfix', 'exportworld'])
        no_lan = providers.resolve(disable={'lan'}, overrides=[PORT])
        self.assertEqual(no_lan.libraries, ['display', 'fixes', 'joinlinkfix', 'drawfix', 'exportworld'])

    def test_manifest_only(self):
        port = providers.resolve(overrides=[PORT])
        manifest_edit, = port.modules[0].edits
        self.assertEqual(manifest_edit.target, 'AndroidManifest.xml')
        manifest_xml = (
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <application>\n'
            '        <activity android:name="com.apportable.activity.VerdeActivity">\n'
            + manifest_edit.before.read_text(encoding='utf-8')
            + '            <meta-data android:name="android.app.shortcuts" android:resource="@xml/shortcuts"/>\n'
            '        </activity>\n'
            '    </application>\n'
            '</manifest>\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            manifest = tree / 'AndroidManifest.xml'
            manifest.write_bytes(manifest_xml.encode())
            edits.apply(tree, port.modules)
            root = ET.fromstring(manifest.read_bytes())
            verde = root.find(f"./application/activity[@{ANDROID}name='com.apportable.activity.VerdeActivity']")
            filters = [([a.attrib[ANDROID + 'name'] for a in f.findall('action')],
                        [c.attrib[ANDROID + 'name'] for c in f.findall('category')],
                        [d.attrib for d in f.findall('data')])
                       for f in verde.findall('intent-filter')]
            self.assertEqual(filters, [
                (['android.intent.action.VIEW'],
                 ['android.intent.category.DEFAULT', 'android.intent.category.BROWSABLE'],
                  [{ANDROID + 'scheme': 'blockheads'}]),
                (['android.intent.action.VIEW'],
                 ['android.intent.category.DEFAULT', 'android.intent.category.BROWSABLE'],
                  [{ANDROID + 'host': 'theblockheads.net', ANDROID + 'pathPrefix': '/join.php',
                    ANDROID + 'scheme': scheme} for scheme in ('http', 'https')]),
                (['android.intent.action.MAIN'], ['android.intent.category.LAUNCHER'], []),
                (['android.net.conn.CONNECTIVITY_CHANGE'], [], []),
            ])
            self.assertEqual([m.attrib for m in verde.findall('meta-data')], [{
                ANDROID + 'name': 'android.app.shortcuts', ANDROID + 'resource': '@xml/shortcuts',
            }])
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                edits.apply(tree, port.modules)

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_queue_hooks(self):
        module, = providers.resolve(overrides=[PORT]).modules
        source = module.sources[0].read_text(encoding='utf-8')
        anchor = 'static uint32_t g_ivarMainMenuUI = 0;'
        self.assertEqual(source.count(anchor), 1)
        stubs = (
            'static id stub_id(id, SEL);\nstatic void stub_v(id, SEL);\n'
            'static char stub_c_id(id, SEL, id);\n'
            '#undef MSG_id\n#undef MSG_v\n#undef MSG_c_id\n'
            '#define MSG_id(o,s) stub_id((o),(s))\n'
            '#define MSG_v(o,s) stub_v((o),(s))\n'
            '#define MSG_c_id(o,s,a) stub_c_id((o),(s),(a))\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'android').mkdir()
            (root / 'android/log.h').touch()
            (root / 'dlfcn.h').touch()
            (root / 'joinlinkfix.c').write_text(source.replace(anchor, stubs + anchor, 1), encoding='utf-8')
            exe = root / 'join_link'
            subprocess.run(['cc', '-std=c11', '-pthread', '-Wall', '-I', root,
                            Path(__file__).with_name('join_link.c'), '-o', exe], check=True)
            subprocess.run([exe], check=True, timeout=5)
