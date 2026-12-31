import os
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from patching import edits, providers, smali
from test_smali import apply


ANDROID = '{http://schemas.android.com/apk/res/android}'
ACTIVITY = (b'        <activity android:configChanges="keyboardHidden|orientation" '
            b'android:name="com.noodlecake.noodlewebview.BlockheadsWebView" '
            b'android:theme="@style/NoActionBar"/>\n')
RESCUE = 'smali_classes3/com/noodlecake/noodlewebview/BlockheadsWebView$BlockheadsWebViewClient.smali'


def manifest(body=ACTIVITY):
    return (b'<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
            b'<application>\n' + body + b'</application></manifest>\n')


class WebViewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_manifest_defaults_rollback_and_errors(self):
        target = self.root / 'AndroidManifest.xml'
        original = manifest()
        target.write_bytes(original)
        self.assertNotIn('webview-orientation', providers.resolve('upstream').providers)
        for preset in ('split', 'candidate'):
            stock = providers.resolve(preset)
            self.assertEqual(stock.providers['webview-orientation'], 'stock')
            self.assertEqual(stock.modules, [])
            self.assertEqual(providers.resolve(preset, disable=['webview-orientation']), stock)
            self.assertEqual(providers.resolve(preset, overrides=['webview-orientation=stock']), stock)
            edits.apply(self.root, stock.modules)
            self.assertEqual(target.read_bytes(), original)
        plan = providers.resolve('split', overrides=['webview-orientation=jarlpenguin'])
        edits.apply(self.root, plan.modules)
        activity, = ET.fromstring(target.read_bytes()).findall('./application/activity')
        self.assertEqual(activity.attrib, {
            ANDROID + 'configChanges': 'keyboardHidden|orientation|screenSize',
            ANDROID + 'name': 'com.noodlecake.noodlewebview.BlockheadsWebView',
            ANDROID + 'screenOrientation': 'behind',
            ANDROID + 'theme': '@style/NoActionBar',
        })
        for bad in (manifest(b''), manifest(ACTIVITY * 2)):
            target.write_bytes(bad)
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                edits.apply(self.root, plan.modules)
            self.assertEqual(target.read_bytes(), bad)

    def test_renderer_rescue_scope(self):
        for rescue in (False, True):
            files = apply(smali.compose(set(smali.FEATURES) - (set() if rescue else {'webview-rescue'})))
            self.assertEqual(b'Screen;->gone(' in files[RESCUE], rescue)
            self.assertEqual([p for p, d in files.items() if b'onRenderProcessGone' in d],
                             [RESCUE] if rescue else [])

    def test_insets_checked_smali(self):
        for preset in ('split', 'candidate'):
            self.assertEqual(providers.resolve(preset).providers['webview-insets'], 'moyai')
        plan = providers.resolve(overrides=['webview-insets=jarlpenguin'])
        module, = plan.modules
        self.assertFalse(module.library or module.jni or 'webview-insets' in plan.enabled)
        self.assertEqual([p.name for p in module.java], ['PageInsets.java'])
        target = self.root / (providers.WEBVIEW + '.smali')
        target.parent.mkdir(parents=True)
        anchor = (b'    invoke-virtual {p0, v0}, Lcom/noodlecake/noodlewebview/BlockheadsWebView;'
                  b'->setContentView(Landroid/view/View;)V\n\n')
        target.write_bytes(anchor + b'    .line 198\n')
        edits.apply(self.root, plan.modules)
        self.assertEqual(target.read_bytes(), anchor +
                         b'    invoke-static {p0, v0}, Lpatches/webview/PageInsets;'
                         b'->install(Landroid/app/Activity;Landroid/view/View;)V\n\n    .line 198\n')
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            edits.apply(self.root, plan.modules)

    @unittest.skipUnless(os.getenv('WEBVIEW_TEST_CLASSPATH'), 'optional Robolectric API 35 test')
    def test_page_insets_layout(self):
        test = Path(__file__).with_name('webview') / 'PageInsetsTest.java'
        cp = os.environ['WEBVIEW_TEST_CLASSPATH']
        with tempfile.TemporaryDirectory() as out:
            subprocess.run(['javac', '-proc:none', '-cp', cp, '-d', out,
                            providers.WEBVIEW_INSETS / 'PageInsets.java', test], check=True)
            subprocess.run(['java', '-cp', os.pathsep.join((out, cp)), 'org.junit.runner.JUnitCore',
                            'patches.webview.PageInsetsTest'], check=True, timeout=120)
