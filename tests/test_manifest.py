"""Check independent manifest switches against the full upstream patch."""
import itertools
import unittest

from patching import providers, smali
from test_smali import apply


ATTRIBUTES = {
    'audio-capture': b'allowAudioPlaybackCapture',
    'fragile-user-data': b'hasFragileUserData',
    'cleartext-traffic': b'usesCleartextTraffic',
}


class ManifestTests(unittest.TestCase):
    def test_shared_application_line(self):
        files = apply(smali.ORIGINAL.read_bytes())
        manifest = files['AndroidManifest.xml']
        application, = (line for line in manifest.splitlines() if b'<application ' in line)
        for attr in (*ATTRIBUTES.values(), b'multiArch', b'use32bitAbi'):
            with self.subTest(attribute=attr):
                self.assertEqual(manifest.count(b'android:' + attr + b'='), 1)
                self.assertIn(b' android:' + attr + b'="true"', application)
        self.assertEqual(manifest.count(b'android:name="apportable.abi_list"'), 1)
        self.assertIn(b'android:name="apportable.abi_list" android:value="armv7a arm64-v8a x86_64"', manifest)
        self.assertEqual(files['apktool.yml'].count(b'targetSdkVersion:'), 1)
        self.assertIn(b'targetSdkVersion: 28\n', files['apktool.yml'])

    def test_independent_switches(self):
        # Disabling a flag removes the attribute. An explicit false would
        # change the platform default, particularly for cleartext at API 27.
        switches = (*ATTRIBUTES, 'target-sdk')
        for preset in ('split', 'candidate'):
            control = apply(smali.compose(providers.resolve(preset).enabled))
            for flags in itertools.product((False, True), repeat=len(switches)):
                disabled = [name for name, off in zip(switches, flags) if off]
                with self.subTest(preset=preset, disabled=disabled):
                    expected = control.copy()
                    for name in disabled:
                        if name == 'target-sdk':
                            expected['apktool.yml'] = control['apktool.yml'].replace(
                                b'targetSdkVersion: 28', b'targetSdkVersion: 27')
                        else:
                            attr = b' android:' + ATTRIBUTES[name] + b'="true"'
                            expected['AndroidManifest.xml'] = expected['AndroidManifest.xml'].replace(attr, b'')
                    plan = providers.resolve(preset, disable=disabled)
                    self.assertEqual(apply(smali.compose(plan.enabled)), expected)
