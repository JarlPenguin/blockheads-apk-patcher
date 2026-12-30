import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import edits, providers


class CameraPermissionTests(unittest.TestCase):
    def test_checked_bridge(self):
        plan = providers.resolve(overrides=['camera-permission=jarlpenguin'])
        module, = plan.modules
        self.assertFalse(module.library or module.jni)
        self.assertEqual([p.name for p in module.java], ['CameraPermission.java'])
        self.assertEqual(providers.resolve(), providers.resolve(disable=['camera-permission']))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / providers.GRANTER
            target.parent.mkdir(parents=True)
            target.write_bytes(b''.join(e.before.read_bytes() for e in module.edits))
            edits.apply(root, plan.modules)
            bridge = target.read_text()
            self.assertIn('CameraPermission;->start(Landroid/app/Activity;ILjava/lang/String;'
                          'Ljava/lang/String;Lpatches/camera/CameraPermission$Result;)V', bridge)
            self.assertIn('->nativePermissionGrantedResult(IZ)V', bridge)
            self.assertNotIn('->doPermissionRequest(', bridge)
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                edits.apply(root, plan.modules)

    @unittest.skipUnless(os.getenv('CAMERA_TEST_CLASSPATH'), 'optional Robolectric API 35 test')
    def test_permission_lifecycle(self):
        test = Path(__file__).with_name('camera') / 'CameraPermissionTest.java'
        cp = os.environ['CAMERA_TEST_CLASSPATH']
        with tempfile.TemporaryDirectory() as out:
            subprocess.run(['javac', '-proc:none', '-cp', cp, '-d', out,
                            providers.CAMERA_PERMISSION / 'CameraPermission.java', test], check=True)
            subprocess.run(['java', '-cp', os.pathsep.join((out, cp)), 'org.junit.runner.JUnitCore',
                            'patches.camera.CameraPermissionTest'], check=True, timeout=120)
