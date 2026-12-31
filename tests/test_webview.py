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
