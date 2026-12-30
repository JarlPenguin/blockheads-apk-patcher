"""Characterize pause, loader-exit, startup-gl, and gl-wait smali behavior."""
import itertools
import tempfile
import unittest
from pathlib import Path

from patching import edits, providers, smali
from test_smali import apply, fixture

FEATURES = ('pause', 'loader-exit', 'startup-gl', 'gl-wait')
ACTIVITY = 'smali/com/apportable/activity/VerdeActivity.smali'
LOADER = 'smali/com/apportable/activity/BackgroundLibraryLoader.smali'
GL = 'smali/com/apportable/gl/GLSurfaceView.smali'
GL1 = 'smali/com/apportable/gl/GLSurfaceView$1.smali'
GL11 = 'smali/com/apportable/gl/GLSurfaceView$1$1.smali'


def slice_between(data, start, end):
    lo = data.index(start)
    return data[lo:data.index(end, lo + len(start)) + len(end)]


class LifecycleTests(unittest.TestCase):
    def test_all_combinations(self):
        for preset in ('split', 'candidate'):
            for bits in itertools.product((False, True), repeat=len(FEATURES)):
                flags = dict(zip(FEATURES, bits))
                disabled = [f for f, on in flags.items() if not on]
                with self.subTest(preset=preset, **flags):
                    files = apply(smali.compose(providers.resolve(preset, disable=disabled).enabled))
                    pause = slice_between(files[ACTIVITY], b'Activity;->onPause()V', b'VerdeActivity$9;')
                    for marker in (b'Thread;->interrupt()V', b'if-lt v0, v1, :cond_0', b'System;->exit(I)V'):
                        self.assertEqual(marker in pause, not flags['pause'])
                    self.assertEqual(pause.count(b'if-eqz v0, :cond_1'), 0 if flags['pause'] else 2)

                    loader = slice_between(files[LOADER], b'Runnable;->run()V', b'.end method')
                    self.assertEqual(b'VerdeActivity;->terminateProcess()V' in loader, flags['loader-exit'])
                    if flags['loader-exit']:
                        self.assertLess(loader.index(b'return-void'), loader.index(b':cond_0'))
                        self.assertLess(loader.index(b':cond_0'), loader.index(b'terminateProcess()V'))
                    else:
                        self.assertGreater(loader.index(b'return-void'), loader.index(b':cond_0'))

                    gl, gl1, gl11 = files[GL], files[GL1], files[GL11]
                    self.assertIn(b'public mHaveEglSurface' if flags['startup-gl'] else b'private mHaveEglSurface', gl)
                    for marker in (b'const-wide/16 v1, 0x64', b'->postDelayed('):
                        self.assertEqual(marker in gl1, flags['startup-gl'])
                    for marker in (b'RunLoop;->processMessages()V', b'goto :goto_0'):
                        self.assertEqual(marker in gl11, flags['startup-gl'])

                    wait = slice_between(gl, b':try_start_4', b':cond_7')
                    for marker in (b'const-wide/16 v0, 0x32', b'->wait(J)V', b'monitor-exit v6', b'return-void'):
                        self.assertEqual(marker in wait, flags['gl-wait'])
                    self.assertEqual(b'->wait()V' in wait, not flags['gl-wait'])
                    self.assertEqual(wait.count(b'goto/16 :goto_0'), 0 if flags['gl-wait'] else 2)

    def test_rollback_matches_fixture(self):
        orig = fixture()
        off = apply(smali.compose(set(smali.FEATURES) - set(FEATURES)))
        bounds = (b'Activity;->onPause()V', b'VerdeActivity$9;')
        self.assertEqual(slice_between(off[ACTIVITY], *bounds), slice_between(orig[ACTIVITY], *bounds))
        for target in (LOADER, GL, GL1, GL11):
            self.assertEqual(off[target], orig[target])

    def test_jarlpenguin_wait_rechecks_until_deadline(self):
        plan = providers.resolve(overrides=['gl-wait=jarlpenguin'])
        self.assertEqual(plan.hooks['GLSurfaceView.readySurface()V'], ['gl-wait=jarlpenguin'])
        module, = plan.modules
        self.assertEqual({change.target for change in module.edits}, {GL})
        # game.patch only contains the wait block. Supply the two missing
        # readySurface anchors and keep the rest of the upstream fixture.
        header = (b'.method public readySurface()V\n    .locals 7\n\n    .prologue\n'
                  b'    const/4 v3, 0x1\n\n    monitor-enter v6\n\n    move v0, v4\n\n'
                  b'    move v1, v4\n\n    :goto_0\n')
        stock = fixture()[GL]
        original = header + stock[stock.index(b'    :try_start_4'):]
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            path = tree / GL
            path.parent.mkdir(parents=True)
            path.write_bytes(original)
            edits.apply(tree, plan.modules)
            body = path.read_bytes()
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                edits.apply(tree, plan.modules)
        setup, loop = body.split(b'    :goto_0\n')
        self.assertIn(b'.locals 13', setup)
        self.assertIn(b'const-wide/16 v9, 0x10', setup)
        self.assertIn(b'add-long/2addr v7, v9', setup)
        self.assertEqual(setup.count(b'->uptimeMillis()J'), 1)
        self.assertEqual(loop.count(b'->uptimeMillis()J'), 1)
        self.assertIn(b'sub-long v9, v7, v9', loop)
        self.assertIn(b'if-lez v5, :gl_wait_timeout', loop)
        self.assertIn(b'{v5, v9, v10}, Ljava/lang/Object;->wait(J)V', loop)
        self.assertEqual(loop.count(b'goto/16 :goto_0'), 2)  # notification and interrupt
        timeout = slice_between(loop, b'    :gl_wait_timeout\n', b'return-void')
        self.assertLess(timeout.index(b'->notifyAll()V'), timeout.index(b'monitor-exit v6'))
        self.assertNotIn(b'->wait()V', loop)

    def test_jarlpenguin_startup_keeps_only_moyai_launch_retry(self):
        orig = fixture()
        for preset in ('split', 'candidate'):
            with self.subTest(preset=preset):
                default = providers.resolve(preset)
                self.assertEqual(default.providers['startup-gl'], 'moyai')
                plan = providers.resolve(preset, overrides=['startup-gl=jarlpenguin'])
                self.assertEqual(plan.providers['startup-gl'], 'jarlpenguin')
                self.assertNotIn('startup-gl', plan.enabled)
                self.assertEqual(plan.hooks['GLSurfaceView$1.run()V'], ['startup-gl=jarlpenguin'])

                moyai = apply(smali.compose(default.enabled))
                composed = apply(smali.compose(plan.enabled))
                rollback = apply(smali.compose(providers.resolve(preset, disable=['startup-gl']).enabled))
                self.assertEqual(composed, rollback)
                self.assertEqual(rollback[GL1], orig[GL1])
                with tempfile.TemporaryDirectory() as tmp:
                    tree = Path(tmp)
                    (tree / GL).parent.mkdir(parents=True)
                    for target in (GL, GL1, GL11):
                        (tree / target).write_bytes(composed[target])
                    edits.apply(tree, plan.modules)
                    self.assertEqual((tree / GL1).read_bytes(), moyai[GL1])
                    self.assertEqual((tree / GL11).read_bytes(), orig[GL11])
                    self.assertEqual((tree / GL).read_bytes(), rollback[GL])
                    with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                        edits.apply(tree, plan.modules)
