"""Resolve one provider per feature before any SDK or build directory is needed."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import binary, display as display_adapter, edits, native, profile
from .edits import Edit, Resource


@dataclass(frozen=True)
class Provider:
    feature: str
    name: str
    library: str = ''
    sources: tuple[Path, ...] = ()
    headers: tuple[Path, ...] = ()
    cflags: tuple[str, ...] = ()
    ldlibs: tuple[str, ...] = ()
    initialization: tuple[str, ...] = ()
    jni: tuple[str, ...] = ()       # DEX class.method(parameters)return
    java: tuple[Path, ...] = ()
    edits: tuple[Edit, ...] = ()
    resources: tuple[Resource, ...] = ()
    arm_words: tuple[tuple[str, Path], ...] = ()
    hooks: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()  # exact feature=provider pairs
    conflicts: tuple[str, ...] = ()
    after: tuple[str, ...] = ()     # library names, when selected
    before: tuple[str, ...] = ()

    def inputs(self):
        yield from self.sources
        yield from self.headers
        yield from self.java
        for _, path in self.arm_words:
            yield path
        for edit in self.edits:
            yield edit.before
            yield edit.after
        for resource in self.resources:
            yield resource.source


# Explicit registry: no source discovery, no prebuilt libraries. Test material
# lives outside both authors' source trees and is never selected by a preset.
FIXTURE = profile.ROOT / 'tests/fixtures/back'
CAMERA_PERMISSION = profile.PATCHES / 'jarlpenguin/camera-permission'
COMPACT_MENU = profile.PATCHES / 'integration/compact-menu'
GRANTER = 'smali_classes3/com/noodlecake/utils/NoodlePermissionGranter.smali'
GL_WAIT = profile.PATCHES / 'jarlpenguin/gl-wait'
JOIN_LINK = profile.PATCHES / 'jarlpenguin/join-link'
MUSIC = profile.PATCHES / 'jarlpenguin/music'
MUSIC_LOOP = profile.PATCHES / 'jarlpenguin/music-loop'
SIGNS = profile.PATCHES / 'jarlpenguin/signs'
SPLASH = profile.PATCHES / 'jarlpenguin/splash'
STORAGE = profile.PATCHES / 'jarlpenguin/storage'
STARTUP_GL = profile.PATCHES / 'jarlpenguin/startup-gl'
WELCOME = profile.PATCHES / 'jarlpenguin/welcome'
WEBVIEW = 'smali_classes3/com/noodlecake/noodlewebview/BlockheadsWebView'
WEBVIEW_INSETS = profile.PATCHES / 'jarlpenguin/webview-insets'
WEBVIEW_ORIENTATION = profile.PATCHES / 'jarlpenguin/webview-orientation'
DISPLAY = Provider('display', 'jarlpenguin', headers=display_adapter.INPUTS)
PROVIDERS = (
    Provider('camera-save', 'jarlpenguin',
             arm_words=(('libApplication.so', profile.PATCHES / 'jarlpenguin/camera-save/armv7.txt'),),
             hooks=('UIImageWriteToSavedPhotosAlbum', 'World.doCameraScreenshot',
                    'GameView.presentSavedToCameraRollAlert')),
    Provider('camera-permission', 'jarlpenguin',
             java=(CAMERA_PERMISSION / 'CameraPermission.java',),
             edits=tuple(Edit(GRANTER, CAMERA_PERMISSION / f'{part}.before.txt',
                              CAMERA_PERMISSION / f'{part}.after.txt')
                         for part in ('callback', 'request')),
             hooks=('NoodlePermissionGranter.grantPermission(Landroid/app/Activity;ILjava/lang/String;)V',)),
    Provider('compact-menu', 'jarlpenguin', library='compactmenu',
             sources=(COMPACT_MENU / 'compactmenu.c',),
             headers=(profile.PATCHES / 'objc.h',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('JNI_OnLoad',), after=('fixes',), before=('lan',),
             hooks=('LoadWorldUI.initWithDelegate:windowInfo:cache:cloudInterface:',
                    'LoadWorldUI.currentWorldChanged:',
                    'LoadWorldUI.windowInfoChanged:')),
    DISPLAY,
    Provider('email', 'jarlpenguin', library='mailinvitefix',
             sources=(profile.PATCHES / 'jarlpenguin/email/mailinvitefix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             hooks=('NSURL.URLWithString:',)),
    Provider('gl-wait', 'jarlpenguin',
             edits=tuple(Edit('smali/com/apportable/gl/GLSurfaceView.smali',
                              GL_WAIT / f'{part}.before.txt', GL_WAIT / f'{part}.after.txt')
                         for part in ('locals', 'deadline', 'wait')),
             hooks=('GLSurfaceView.readySurface()V',)),
    Provider('join-link', 'jarlpenguin', library='joinlinkfix',
             sources=(JOIN_LINK / 'joinlinkfix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             edits=(Edit('AndroidManifest.xml',
                         JOIN_LINK / 'manifest.before.txt', JOIN_LINK / 'manifest.after.txt'),),
             hooks=('VerdeHandleURI', 'GameView.delayedOpenURLIfNeeded')),
    Provider('music', 'jarlpenguin', library='audiofix',
             sources=(MUSIC / 'audiofix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('lan',), before=('drawfix',),
             hooks=('AVAudioPlayer.dealloc',
                    'MJSoundManager.restartMusicAfterActiveEvent:',
                    'AVAudioPlayer.play',
                    'AVAudioPlayer.pause',
                    'AVAudioPlayer.stop',
                    'MJSoundManager.loadMP3IfSafe:withTimeOffset:',
                    'MJSoundManager.safeToPlayMP3s',
                    'GameView.didEnterBackground',
                    'GameView.didBecomeActive',
                    'MJSoundManager.playMP3IfSafe:withTimeOffset:')),
    Provider('music-loop', 'jarlpenguin',
             edits=(Edit('smali/com/apportable/media/AudioPlayer.smali',
                         MUSIC_LOOP / 'loop.before.txt', MUSIC_LOOP / 'loop.after.txt'),),
             hooks=('AudioPlayer.setNumberOfLoops(II)V',)),
    Provider('paint', 'jarlpenguin', library='paintmixfix',
             sources=(profile.PATCHES / 'jarlpenguin/paint/paintmixfix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             hooks=('PaintMixUI.render:translation:pinchScale:',
                    'PaintMixUI.setWorkbench:blockhead:craftableItemObject:')),
    Provider('selection', 'jarlpenguin', library='worldselectionfix',
             sources=(profile.PATCHES / 'jarlpenguin/selection/worldselectionfix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             hooks=('MainMenuUI.selectMostRecentlyPlayedWorld',)),
    Provider('signs', 'jarlpenguin', library='signfix',
             sources=(SIGNS / 'signfix.c',), headers=(SIGNS / 'paste.h',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             jni=('com/apportable/ui/TextView.signfixIsCreatingSign()Z',),
             edits=tuple(Edit('smali/com/apportable/ui/TextView.smali',
                              SIGNS / f'{part}.before.txt', SIGNS / f'{part}.after.txt')
                         for part in ('native', 'editor')),
             hooks=('UIManager.displaySignUIForSign:', 'BlockTextPromptAlertView.text',
                    'BlockTextPromptAlertView.textViewDidChange:', 'TextView._setBackgroundColor(I)V')),
    Provider('sounds', 'jarlpenguin', library='sfxexitfix',
             sources=(profile.PATCHES / 'jarlpenguin/sounds/sfxexitfix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             hooks=('GameView.actuallyDoExitWorldRightNowReallyNow',)),
    Provider('splash', 'jarlpenguin',
             edits=(*(Edit('smali/com/apportable/app/SplashScreen.smali',
                           SPLASH / f'{part}.before.txt', SPLASH / f'{part}.after.txt')
                      for part in ('fields', 'letterbox', 'select', 'hide', 'reselect', 'show')),
                    Edit('smali/com/apportable/activity/VerdeActivity.smali',
                         SPLASH / 'activity.before.txt', SPLASH / 'activity.after.txt')),
             hooks=('SplashScreen.getSplashScreen()Ljava/io/InputStream;',
                    'SplashScreen.hide(Landroid/widget/FrameLayout;)V',
                    'SplashScreen.show(Landroid/widget/FrameLayout;)V',
                    'VerdeActivity.onConfigurationChanged(Landroid/content/res/Configuration;)V')),
    Provider('startup-gl', 'jarlpenguin',
             edits=(Edit('smali/com/apportable/gl/GLSurfaceView$1.smali',
                         STARTUP_GL / 'retry.before.txt', STARTUP_GL / 'retry.after.txt'),),
             hooks=('GLSurfaceView$1.run()V',)),
    Provider('storage', 'jarlpenguin',
             edits=(Edit('smali/com/apportable/Lifecycle$1.smali',
                         STORAGE / 'splash.before.txt', STORAGE / 'splash.after.txt'),
                    *(Edit('smali/com/apportable/activity/VerdeActivity.smali',
                           STORAGE / f'{part}.before.txt', STORAGE / f'{part}.after.txt')
                      for part in ('field', 'startup', 'request', 'grant', 'deny'))),
             hooks=('Lifecycle$1.run()V', 'VerdeActivity.onCreate(Landroid/os/Bundle;)V',
                    'VerdeActivity.onRequestPermissionsResult(I[Ljava/lang/String;[I)V')),
    Provider('webview-insets', 'jarlpenguin',
             java=(WEBVIEW_INSETS / 'PageInsets.java',),
             edits=(Edit(WEBVIEW + '.smali',
                         WEBVIEW_INSETS / 'page.before.txt',
                         WEBVIEW_INSETS / 'page.after.txt'),),
             hooks=('BlockheadsWebView.onCreate(Landroid/os/Bundle;)V',)),
    Provider('webview-orientation', 'jarlpenguin',
             edits=(Edit('AndroidManifest.xml',
                         WEBVIEW_ORIENTATION / 'activity.before.txt',
                         WEBVIEW_ORIENTATION / 'activity.after.txt'),)),
    Provider('welcome', 'jarlpenguin', library='welcomefix',
             sources=(WELCOME / 'welcomefix.c',),
             cflags=('-Wall',), ldlibs=('-llog', '-ldl'),
             initialization=('constructor',), after=('fixes',), before=('lan',),
             edits=tuple(Edit(WEBVIEW + suffix + '.smali',
                              WELCOME / f'{part}.before.txt', WELCOME / f'{part}.after.txt')
                         for part, suffix in (('helpers', ''), ('display', ''),
                                              ('editor', ''), ('done', '$4'))),
             hooks=('GameView.viewServerWelcomeMessage:customRules:allowEdit:',
                    'NSString.stringByReplacingOccurrencesOfString:withString:',
                    'NSString.componentsSeparatedByCharactersInSet:',
                    'BlockheadsWebView.onCreate(Landroid/os/Bundle;)V',
                    'BlockheadsWebView$4.onClick(Landroid/view/View;)V')),
    Provider('back-button', 'fixture', library='backfixture',
             sources=(FIXTURE / 'probe.c',), cflags=('-Wall', '-Werror'),
             initialization=('constructor', 'JNI_OnLoad'),
             jni=('fixture/BackFixture.ready()Z',),
             java=(FIXTURE / 'BackFixture.java',),
             edits=(Edit('smali/com/apportable/activity/VerdeActivity.smali',
                         FIXTURE / 'before.txt', FIXTURE / 'after.txt'),),
             hooks=('VerdeActivity.onBackPressed()V',), after=('fixes',), before=('lan',)),
)
STOCK = {'paused-audio', 'audio-wait', 'run-loop'}
KEEP = {'server-directory', 'more-games', 'tls', 'world-credit', 'fonts', 'export', 'drawfix'}

# Native wrappers save and call their predecessor in installation order.
# The two onCreate edits touch separate smali instructions, checked by edits.apply.
# New chains require an explicit source review.
CHAINS = {
    'EvolutionViewController.drawFrame': ['display=moyai', 'display=jarlpenguin', 'join-link=moyai'],
    'LoadWorldUI.optionsButton:': ['lan=moyai', 'export=moyai'],
    'LoadWorldUI.windowInfoChanged:': ['compact-menu=jarlpenguin', 'lan=moyai', 'export=moyai'],
    'GameView.didBecomeActive': ['selection=moyai', 'music=jarlpenguin'],
    'GameView.didEnterBackground': ['lan=moyai', 'music=jarlpenguin'],
    'BlockheadsWebView.onCreate(Landroid/os/Bundle;)V': ['webview-insets=jarlpenguin', 'welcome=jarlpenguin'],
}


def upstream_hooks(feature, parts):
    """Read the registration tables, excluding ivar triples."""
    if feature in native.FEATURES:
        text = parts[f'{feature}.inc'].split(native.INSTALL)[1].decode()
    elif feature in ('display', 'lan', 'export', 'drawfix'):
        lib = 'exportworld' if feature == 'export' else feature
        text = (profile.PATCHES / f'{lib}.c').read_text(encoding='utf-8')
        if feature == 'export':
            selectors = re.findall(r'\{"([\w:]+)", \w+, &orig\w+\}', text)
            return ['LoadWorldUI.' + s for s in selectors + ['exportWorldButton:']]
        if feature == 'drawfix':
            return re.findall(r'\{"(__wrap_\w+)", 0x', text)
    elif feature == 'back-button':
        return ['VerdeActivity.onBackPressed()V']
    else:
        return []
    targets = [f'{cls}.{method}' for cls, method in
               re.findall(r'\{"(\w+)", "([\w:]+)", \w+, (?:&\w+|0)\}', text)]
    if not targets:
        raise ValueError(f'Review upstream hook registrations for {feature}')
    extra = {'join-link': ['VerdeHandleURI'], 'display': ['VerdeGeometryChangedHandler'],
             'lan': ['BHNetClientMatch.moyaiLook']}
    return targets + extra.get(feature, [])


def load_order(enabled, modules):
    # Keep all five upstream positions as anchors, even for omitted libraries.
    previous = None
    deps = {}
    for name in profile.LIBRARIES:
        deps[name] = {previous} if previous else set()
        previous = name
    for m in modules:
        if not m.library:
            continue
        if m.library in deps or m.library == 'bhrt' or not re.fullmatch(r'[a-z][a-z0-9_]*', m.library):
            raise ValueError(f'Invalid or duplicate library: {m.library}')
        deps[m.library] = set(m.after)
    for m in modules:
        if not set(m.before + m.after) <= deps.keys():
            raise ValueError(f'Unknown load order anchor for {m.feature}')
        for name in m.before:
            deps[name].add(m.library)
    ordered = []
    while deps:
        ready = next((n for n, needs in deps.items() if not needs.intersection(deps)), None)
        if not ready:
            raise ValueError(f'Library load cycle: {sorted(deps)}')
        del deps[ready]
        if ready not in profile.LIBRARIES or profile.LIBRARIES[ready] & enabled:
            ordered.append(ready)
    return ordered


def upstream_features(choices):
    # The scale adapter needs the entire display scaffold, including the smali.
    return {f for f, p in choices.items() if p == 'moyai' or (f, p) == (DISPLAY.feature, DISPLAY.name)}


@dataclass
class Selection:
    preset: str
    providers: dict[str, str]
    modules: list[Provider]
    libraries: list[str]
    hooks: dict[str, list[str]]

    @property
    def enabled(self):
        return upstream_features(self.providers)

    def report(self):
        return json.dumps({
            'profile': self.preset, 'providers': self.providers,
            'test_only': 'fixture' in self.providers.values(),
            'omitted_upstream': sorted(set(profile.FEATURES) - self.enabled),
            'binary_groups': ([f for f in binary.GROUPS if f in self.enabled]
                              + [m.feature for m in self.modules if m.arm_words]),
            'libraries': self.libraries, 'hooks': self.hooks,
            'core': ['translator', 'Screen.start', 'Screen.fixes'],
            'modules': {m.feature: {
                'library': m.library, 'requires': m.requires, 'conflicts': m.conflicts,
                **({'adapts': 'display'} if m == DISPLAY else {}),
                'initialization': m.initialization, 'before': m.before, 'after': m.after,
                'inputs': [p.relative_to(profile.ROOT).as_posix() for p in m.inputs()],
                'targets': ([e.target for e in (*m.edits, *m.resources)]
                            + [f'lib/armeabi-v7a/{name}' for name, _ in m.arm_words]),
                'cflags': m.cflags, 'ldlibs': m.ldlibs, 'jni': m.jni,
            } for m in self.modules},
        }, indent=2, sort_keys=True) + '\n'


def resolve(preset='split', disable=(), overrides=()):
    if preset not in ('upstream', 'split', 'candidate'):
        raise ValueError(f'Unknown profile: {preset}')
    if preset == 'upstream' and (disable or overrides):
        raise ValueError('Changing a provider requires the split profile or candidate')
    choices = {f: 'stock' if preset == 'candidate' and f in STOCK else 'moyai'
               for f in profile.FEATURES}
    # Extra features have no upstream fragments. Keep them out of profile.prepare.
    if preset != 'upstream':
        for module in PROVIDERS:
            choices.setdefault(module.feature, 'stock')
    seen = set()
    for spec in [*(f'{f}=stock' for f in disable), *overrides]:
        feature, sep, name = spec.partition('=')
        if not sep or not name:
            raise ValueError('Expected --provider FEATURE=PROVIDER')
        if feature not in choices:
            raise ValueError(f'unknown patches: {feature}; see --list-patches')
        if name == 'moyai' and feature not in profile.FEATURES:
            raise ValueError(f'No upstream implementation for {feature}')
        if feature in seen:
            raise ValueError(f'Multiple selections for {feature}')
        if preset == 'candidate' and (name == 'fixture' or
                                      (feature in STOCK | KEEP and name != choices[feature])):
            raise ValueError(f'Unsupported candidate selection: {spec}')
        seen.add(feature)
        choices[feature] = name

    selected = {f'{f}={p}' for f, p in choices.items()}
    modules = []
    for feature, name in choices.items():
        if name in ('moyai', 'stock'):
            continue
        matches = [m for m in PROVIDERS if (m.feature, m.name) == (feature, name)]
        if len(matches) != 1:
            raise ValueError(f'Unknown or duplicate provider: {feature}={name}')
        m = matches[0]
        if set(m.requires) - selected or set(m.conflicts) & selected:
            raise ValueError(f'Unsatisfied requirements or conflicts for {feature}={name}')
        if feature == 'display' and m != DISPLAY:
            raise ValueError(f'Invalid display adapter: {name}')
        if (bool(m.library) != bool(m.sources) or bool(m.library) != bool(m.initialization)
                or set(m.initialization) - {'constructor', 'JNI_OnLoad'}
                or (not m.library and (m.after or m.before or m.jni))):
            raise ValueError(f'Incomplete native provider: {feature}')
        if (not (m.library or m.edits or m.resources or m.arm_words or m == DISPLAY)
                or any(p.suffix != '.c' for p in m.sources)):
            raise ValueError(f'Missing implementation or non-C input: {feature}')
        for path in m.inputs():
            if not path.is_file():
                raise ValueError(f'Missing provider input: {path}')
        modules.append(m)
    edits.validate(modules)
    enabled = upstream_features(choices)
    order = load_order(enabled, modules)
    # Native wrappers must be checked in loader order. LAN also calls its
    # saved windowInfoChanged: directly when creating the hosting button.
    positions = {f'{f}={choices[f]}': order.index(lib)
                 for lib, features in profile.LIBRARIES.items() for f in features if f in enabled}
    positions.update({f'{m.feature}={m.name}': order.index(m.library) for m in modules if m.library})
    hooks = {}
    parts = native.split(native.ORIGINAL.read_bytes())
    for feature in ('display', *native.FEATURES, 'lan', 'drawfix', 'export', 'back-button'):
        if feature in enabled:
            owner = choices[feature]
            for target in upstream_hooks(feature, parts):
                hooks.setdefault(target, []).append(f'{feature}={owner}')
    for module in modules:
        for target in module.hooks:
            hooks.setdefault(target, []).append(f'{module.feature}={module.name}')
    for target, owners in hooks.items():
        if len(owners) > 1 and all(o in positions for o in owners):
            owners.sort(key=positions.get)
        expected = [o for o in CHAINS.get(target, ()) if o in selected]
        if len(owners) > 1 and owners != expected:
            raise ValueError(f'Conflicting hooks for {target}: {owners}')
    return Selection(preset, choices, modules, order, hooks)
