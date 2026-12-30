import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from patching import edits, native, profile, providers

MUSIC = 'music=jarlpenguin'
LOOP = 'music-loop=jarlpenguin'
SHA256 = '2146e598099c3a62b792679d04535ac33a32f7a9ce88a677dc20736c327ea58b'
AUDIO_PLAYER = 'smali/com/apportable/media/AudioPlayer.smali'
LOOP_HOOK = 'AudioPlayer.setNumberOfLoops(II)V'
ACTIVE = 'GameView.didBecomeActive'
BACKGROUND = 'GameView.didEnterBackground'


def source_hooks(source):
    classes = dict(re.findall(r'\b(\w+)\s*=\s*getClass\("(\w+)"\);', source))
    table = source.split('struct HookSpec specs[] = {', 1)[1].split('};', 1)[0]
    return tuple(f'{classes[var]}.{sel}' for var, sel in re.findall(r'\{\s*(\w+),\s*"([^"]+)"', table))


class MusicTests(unittest.TestCase):
    def test_source_hooks_and_metadata(self):
        module, = providers.resolve(overrides=[MUSIC]).modules
        src = profile.PATCHES / 'jarlpenguin/music/audiofix.c'
        data = src.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), SHA256)
        self.assertEqual((module.library, module.sources, module.ldlibs), ('audiofix', (src,), ('-llog', '-ldl')))
        self.assertEqual((module.initialization, module.after, module.before), (('constructor',), ('lan',), ('drawfix',)))
        self.assertFalse(module.jni or module.java or module.edits or module.resources
                         or module.arm_words or module.requires or module.conflicts)
        hooks = source_hooks(data.decode('utf-8'))
        self.assertEqual((len(hooks), module.hooks), (10, hooks))

    def test_replacement_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def prepare(plan):
                patch, sources, java = profile.prepare(Path(tmp), plan.enabled, plan.libraries)
                return (next(p for p in sources if p.name == 'fixes.c').read_bytes(),
                        patch.read_bytes(), next(p for p in java if p.name == 'Screen.java').read_bytes())

            for preset in ('split', 'candidate'):
                with self.subTest(preset=preset):
                    control = providers.resolve(preset)
                    full = prepare(control)
                    self.assertIn(b'FIX("music"', full[0])
                    self.assertEqual((control.providers['music'], control.providers['music-loop']), ('moyai', 'stock'))
                    off = providers.resolve(preset, disable=['music'])
                    stock = prepare(off)
                    self.assertNotIn(b'FIX("music"', stock[0])
                    port = providers.resolve(preset, overrides=[MUSIC])
                    fixes, patch, screen = prepare(port)
                    self.assertEqual((fixes, patch), stock[:2])
                    self.assertEqual((screen.count(b'"audiofix"'), screen.replace(b'"audiofix", ', b'')), (1, stock[2]))
                    self.assertIn(b'"lan", "audiofix", "drawfix"', screen)
                    module, = port.modules
                    self.assertEqual(port.hooks, {**off.hooks, **{h: [MUSIC] for h in module.hooks},
                                                  ACTIVE: ['selection=moyai', MUSIC], BACKGROUND: ['lan=moyai', MUSIC]})
                    self.assertEqual(prepare(providers.resolve(preset)), full)

    def test_without_libfixes(self):
        disabled = set(native.FEATURES) - {'music'}
        with_lan = providers.resolve(disable=disabled, overrides=[MUSIC])
        self.assertEqual(with_lan.libraries, ['display', 'lan', 'audiofix', 'drawfix', 'exportworld'])
        self.assertEqual((with_lan.hooks[ACTIVE], with_lan.hooks[BACKGROUND]), ([MUSIC], ['lan=moyai', MUSIC]))
        no_lan = providers.resolve(disable=disabled | {'lan'}, overrides=[MUSIC])
        self.assertEqual(no_lan.libraries, ['display', 'audiofix', 'drawfix', 'exportworld'])
        self.assertEqual((no_lan.hooks[ACTIVE], no_lan.hooks[BACKGROUND]), ([MUSIC], [MUSIC]))

    def test_music_loop_edit_and_rollback(self):
        module, = providers.resolve(overrides=[LOOP]).modules
        self.assertEqual(module.hooks, (LOOP_HOOK,))
        self.assertFalse(module.library or module.sources or module.initialization or module.jni
                         or module.java or module.resources or module.arm_words or module.requires or module.conflicts)
        edit, = module.edits
        before, after = edit.before.read_bytes(), edit.after.read_bytes()
        self.assertEqual(edit.target, AUDIO_PLAYER)
        self.assertEqual(after, before.replace(b'    if-ne p1, v2, :cond_2\n', b'    if-eqz p1, :cond_2\n', 1))
        self.assertNotEqual(after, before)
        head, tail = b'.method public setNumberOfLoops(II)V\n', b'    :cond_2\n    return-void\n.end method\n'
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / AUDIO_PLAYER
            target.parent.mkdir(parents=True)
            target.write_bytes(head + before + tail)
            edits.apply(Path(tmp), [module])
            self.assertEqual(target.read_bytes(), head + after + tail)
            for bad in (head + tail, head + before + before + tail):
                target.write_bytes(bad)
                with self.assertRaises(ValueError):
                    edits.apply(Path(tmp), [module])
                self.assertEqual(target.read_bytes(), bad)
        for preset in ('split', 'candidate'):
            base, port = providers.resolve(preset), providers.resolve(preset, overrides=[LOOP])
            self.assertEqual((port.enabled, port.libraries, port.hooks),
                             (base.enabled, base.libraries, {**base.hooks, LOOP_HOOK: [LOOP]}))
        for spec in (MUSIC, LOOP):
            with self.assertRaises(ValueError):
                providers.resolve('upstream', overrides=[spec])
