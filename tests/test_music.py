import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from patching import edits, native, profile, providers

MUSIC = 'music=jarlpenguin'
LOOP = 'music-loop=jarlpenguin'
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
        self.assertEqual((module.library, module.sources, module.ldlibs), ('audiofix', (src,), ('-llog', '-ldl')))
        self.assertEqual((module.initialization, module.after, module.before), (('constructor',), ('lan',), ('drawfix',)))
        self.assertFalse(module.jni or module.java or module.edits or module.resources
                         or module.arm_words or module.requires or module.conflicts)
        hooks = source_hooks(data.decode('utf-8'))
        self.assertEqual((len(hooks), module.hooks), (10, hooks))

    @unittest.skipUnless(shutil.which('cc'), 'host C compiler unavailable')
    def test_zero_time_recovery_hooks(self):
        # Compile the actual hooks with typed Objective-C message stubs, without the Android loader.
        source = (profile.PATCHES / 'jarlpenguin/music/audiofix.c').read_text(encoding='utf-8')
        start = source.index('static uint32_t g_ivarMp3Player')
        end = source.index('static int install(void)', start)
        prefix = r'''
#include <assert.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef void *id, *IMP, *Class;
typedef const char *SEL;
typedef struct { int refs; } Path;
typedef struct { int playing; double time; } Player;
typedef struct { char pad, fading; id player, path; } Mgr;
static Mgr g_mgr;
static int g_calls;
static id g_last_path;
static double g_last_off;
static SEL selReg(const char *s) { return s; }
static Class getClass(const char *s) { return strcmp(s, "MJSoundManager") ? 0 : &g_mgr; }
static id MSG_id(id o, SEL s) {
    if (!strcmp(s, "instance")) return o;
    if (!strcmp(s, "lastPlayedMP3Path")) return ((Mgr *)o)->path;
    assert(!strcmp(s, "retain"));
    ((Path *)o)->refs++;
    return o;
}
static void MSG_v(id o, SEL s) {
    assert(!strcmp(s, "release") && ((Path *)o)->refs > 0);
    ((Path *)o)->refs--;
}
static char MSG_c(id o, SEL s) { assert(!strcmp(s, "isPlaying")); return (char)((Player *)o)->playing; }
static double MSG_d(id o, SEL s) { assert(!strcmp(s, "currentTime")); return ((Player *)o)->time; }
static void MSG_v_id_d(id o, SEL s, id p, double t) {
    (void)o; assert(!strcmp(s, "playMP3IfSafe:withTimeOffset:"));
    g_calls++; g_last_path = p; g_last_off = t;
}
#define LOGI(...) ((void)0)
#define LOGV(...) ((void)0)
'''
        suffix = r'''
static char orig_play(id s, SEL c) { (void)c; ((Player *)s)->playing = 1; return 1; }
static void orig_stop(id s, SEL c) { (void)c; ((Player *)s)->playing = 0; }
static void orig_noop(id s, SEL c) { (void)s; (void)c; }
static void orig_load(id s, SEL c, id p, double t) {
    (void)s; (void)c; (void)p; (void)t;
    my_dealloc(g_mgr.player, "dealloc");
}
static void expect_restart(id path, double offset) {
    g_calls = 0;
    my_restart(&g_mgr, "restartMusicAfterActiveEvent:", 1);
    assert(g_calls == (path != NULL));
    if (path) assert(g_last_path == path && g_last_off == offset);
    my_restart(&g_mgr, "restartMusicAfterActiveEvent:", 1);
    assert(g_calls == (path != NULL));
}

int main(void) {
    Path world = { 1 }, menu = { 1 };
    Player p = { 0, 0.0 };
    enum State { IDLE, PLAYING, PAUSED, FINISHED, REPLACING, FADING };
    const struct { enum State state; double time; id expected; } cases[] = {
        { IDLE, 0, NULL }, { PLAYING, 0, &world }, { IDLE, 0, NULL },
        { PAUSED, 0, &world }, { PAUSED, 12.5, &world }, { PLAYING, -1, NULL },
        { FINISHED, 0, NULL }, { REPLACING, 0, NULL }, { FADING, 0, NULL }
    };
    g_ivarMp3Player = (uint32_t)offsetof(Mgr, player);
    g_ivarFadingOut = (uint32_t)offsetof(Mgr, fading);
    g_selCurrentTime = "currentTime";
    g_selIsPlaying = "isPlaying";
    g_origPlay = orig_play; g_origPause = orig_stop; g_origStop = orig_stop;
    g_origDealloc = orig_noop; g_origLoad = orig_load;
    g_origGameBackground = orig_noop; g_origGameActive = orig_noop;
    g_origMusicPlay = MSG_v_id_d;
    g_mgr.path = &world;

    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        enum State state = cases[i].state;
        g_mgr.player = &p;
        g_mgr.fading = state == FADING;
        p.time = cases[i].time;
        if (state != IDLE) my_play(&p, "play");
        if (state == PAUSED) { my_pause(&p, "pause"); p.time = 0; }
        if (state == FINISHED) p.playing = 0;
        my_stop(&p, "stop");
        if (state == REPLACING) my_load(&g_mgr, "loadMP3IfSafe:withTimeOffset:", &menu, 0.0);
        else my_dealloc(&p, "dealloc");
        assert(!g_mgr.player);
        expect_restart(cases[i].expected, cases[i].time);
    }
    /* Home disconnects the client: the new menu request replaces the world song. */
    g_mgr.fading = 0;
    g_mgr.player = &p;
    my_play(&p, "play"); p.time = 0.0; my_stop(&p, "stop");
    my_dealloc(&p, "dealloc");
    my_gameBackground(&g_mgr, "didEnterBackground");
    g_calls = 0;
    my_musicPlay(&g_mgr, "playMP3IfSafe:withTimeOffset:", &menu, 0.0);
    assert(!g_calls);
    my_gameActive(&g_mgr, "didBecomeActive");
    expect_restart(&menu, 0.0);
    assert(world.refs == 1 && menu.refs == 1);
    (void)my_safeToPlayMP3s;
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'audiofix_test'
            subprocess.run(['cc', '-std=c11', '-pthread', '-Wall', '-Wextra', '-Werror',
                            '-x', 'c', '-', '-o', str(exe)],
                           input=prefix + source[start:end] + suffix, text=True, check=True)
            subprocess.run([exe], cwd=tmp, check=True, timeout=5)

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
