import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build_split as build
from patching import edits, native, profile, providers
from test_smali import apply


BACK = 'back-button=fixture'
FIXTURE = providers.resolve(overrides=[BACK]).modules[0]


class ProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_controls_and_candidate(self):
        for preset in ('upstream', 'split'):
            plan = providers.resolve(preset)
            self.assertEqual(plan.enabled, set(profile.FEATURES))
            self.assertEqual(plan.modules, [])
            self.assertEqual(plan.libraries, list(profile.LIBRARIES))
            self.assertNotIn('fixture', plan.report())
            selected = {f'{f}={p}' for f, p in plan.providers.items()}
            active = {k: owners for k, v in providers.CHAINS.items()
                      if len(owners := [o for o in v if o in selected]) > 1}
            self.assertEqual(len(active), 3)
            self.assertEqual({k: v for k, v in plan.hooks.items() if len(v) > 1}, active)
        plan = providers.resolve('candidate')
        self.assertEqual(plan.enabled, set(profile.FEATURES) - {'paused-audio', 'audio-wait', 'run-loop'})
        self.assertTrue(providers.KEEP <= plan.enabled)
        report = json.loads(plan.report())
        self.assertEqual(report['binary_groups'], ['fonts', 'server-directory', 'world-credit', 'tls'])
        self.assertFalse(report['test_only'])
        self.assertEqual(providers.resolve(disable=['privacy']),
                         providers.resolve(overrides=['privacy=stock']))

    def test_controls_ignore_missing_downstream_inputs(self):
        missing = replace(FIXTURE, sources=(self.root / 'missing.c',))
        with patch.object(providers, 'PROVIDERS', (missing,)):
            for preset in ('upstream', 'split', 'candidate'):
                self.assertEqual(providers.resolve(preset).modules, [])
            with self.assertRaisesRegex(ValueError, 'Missing provider input'):
                providers.resolve(overrides=[BACK])

    def test_providers_sharing_load_anchors(self):
        ports = {'email=jarlpenguin': 'mailinvitefix', 'join-link=jarlpenguin': 'joinlinkfix',
                 'paint=jarlpenguin': 'paintmixfix',
                 'selection=jarlpenguin': 'worldselectionfix',
                 'signs=jarlpenguin': 'signfix', 'sounds=jarlpenguin': 'sfxexitfix',
                 'welcome=jarlpenguin': 'welcomefix'}
        for preset in ('split', 'candidate'):
            for choices in itertools.chain.from_iterable(
                    itertools.combinations(ports, n) for n in range(2, len(ports) + 1)):
                with self.subTest(preset=preset, choices=choices):
                    plan = providers.resolve(preset, overrides=choices)
                    self.assertEqual(plan, providers.resolve(preset, overrides=choices[::-1]))
                    libraries = [ports[key] for key in choices]
                    self.assertEqual(plan.libraries, ['display', 'fixes', *libraries,
                                                      'lan', 'drawfix', 'exportworld'])
                    for module in plan.modules:
                        for target in module.hooks:
                            self.assertEqual(plan.hooks[target], [f'{module.feature}={module.name}'])

    def test_selection_leaves_resume_available_to_audio(self):
        active = 'GameView.didBecomeActive'
        reset = 'MainMenuUI.selectMostRecentlyPlayedWorld'
        # The reviewed audio chain must not allow arbitrary resume hooks.
        audio = providers.Provider('music', 'fixture', library='audiofixture', sources=FIXTURE.sources,
                                   initialization=FIXTURE.initialization, hooks=(active,))
        with patch.object(providers, 'PROVIDERS', (*providers.PROVIDERS, audio)):
            with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                providers.resolve(overrides=['music=fixture'])
            plan = providers.resolve(overrides=['selection=jarlpenguin', 'music=fixture'])
            self.assertEqual(plan.hooks[active], ['music=fixture'])
            self.assertEqual(plan.hooks[reset], ['selection=jarlpenguin'])

    def test_join_link_shared_interactions_and_hooks(self):
        draw_frame = 'EvolutionViewController.drawFrame'
        hooks = ('VerdeHandleURI', 'GameView.delayedOpenURLIfNeeded')
        for preset, display, sel in itertools.product(
                ('split', 'candidate'), ('moyai', 'stock'), ('moyai', 'jarlpenguin', 'stock')):
            opts = [f'display={display}', f'selection={sel}']
            with self.subTest(preset=preset, opts=opts):
                base = providers.resolve(preset, overrides=opts)
                plan = providers.resolve(preset, overrides=[*opts, 'join-link=jarlpenguin'])
                self.assertEqual(plan, providers.resolve(preset, overrides=['join-link=jarlpenguin', *opts]))
                self.assertEqual(plan.hooks.get(draw_frame), ['display=moyai'] if display == 'moyai' else None)
                self.assertEqual(plan.hooks.get('MainMenuUI.selectMostRecentlyPlayedWorld'),
                                 base.hooks.get('MainMenuUI.selectMostRecentlyPlayedWorld'))
                for hook in hooks:
                    self.assertEqual(plan.hooks[hook], ['join-link=jarlpenguin'])
                if sel == 'jarlpenguin':
                    self.assertLess(plan.libraries.index('joinlinkfix'),
                                    plan.libraries.index('worldselectionfix'))

        for hook, opts in ((hooks[0], [BACK]), *((h, [BACK, 'join-link=jarlpenguin']) for h in hooks)):
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with self.subTest(hook=hook, opts=opts), patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

    def test_splash_interactions_and_shared_activity_edits(self):
        hooks = ('SplashScreen.getSplashScreen()Ljava/io/InputStream;',
                 'SplashScreen.hide(Landroid/widget/FrameLayout;)V',
                 'SplashScreen.show(Landroid/widget/FrameLayout;)V',
                 'VerdeActivity.onConfigurationChanged(Landroid/content/res/Configuration;)V')
        for preset in ('split', 'candidate'):
            for display, storage in itertools.product(('moyai', 'jarlpenguin', 'stock'), ('stock', 'jarlpenguin')):
                opts = [f'display={display}', f'storage={storage}']
                base = providers.resolve(preset, overrides=opts)
                plan = providers.resolve(preset, overrides=[*opts, 'splash=jarlpenguin'])
                self.assertEqual(plan, providers.resolve(preset, overrides=['splash=jarlpenguin', *opts]))
                self.assertEqual(plan.enabled, base.enabled)
                self.assertEqual(plan.libraries, base.libraries)
                self.assertEqual(plan.providers, {**base.providers, 'splash': 'jarlpenguin'})
                self.assertEqual(plan.hooks, {**base.hooks, **{h: ['splash=jarlpenguin'] for h in hooks}})
        for hook in hooks:
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with self.subTest(hook=hook), patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=[BACK, 'splash=jarlpenguin'])
        activity_target = 'smali/com/apportable/activity/VerdeActivity.smali'
        splash_target = 'smali/com/apportable/app/SplashScreen.smali'
        splash_anchor = (providers.SPLASH / 'activity.before.txt').read_text(encoding='utf-8')
        for display, back, storage in itertools.product(
                ('moyai', 'jarlpenguin', 'stock'), ('moyai', 'stock', 'fixture'), ('stock', 'jarlpenguin')):
            with self.subTest(display=display, back=back, storage=storage):
                plan = providers.resolve(
                    overrides=[f'display={display}', f'back-button={back}', f'storage={storage}',
                               'splash=jarlpenguin'])
                diff, _, _ = profile.prepare(self.root, plan.enabled, plan.libraries, display=display)
                tree = self.root / f'splash-{display}-{back}-{storage}'
                target = tree / activity_target
                target.parent.mkdir(parents=True, exist_ok=True)
                content = (apply(diff.read_bytes())[activity_target].decode('utf-8')
                           + '\n.method public onConfigurationChanged(Landroid/content/res/Configuration;)V\n'
                           + splash_anchor + '.end method\n')
                for module in plan.modules:
                    for edit in module.edits:
                        if edit.target == activity_target and edit.before.name not in ('activity.before.txt', 'before.txt'):
                            text = edit.before.read_text(encoding='utf-8')
                            if text not in content:
                                content += '\n' + text
                        elif edit.target != activity_target:
                            path = tree / edit.target
                            path.parent.mkdir(parents=True, exist_ok=True)
                            with path.open('a', encoding='utf-8') as f:
                                f.write(edit.before.read_text(encoding='utf-8'))
                target.write_text(content, encoding='utf-8')
                edits.apply(tree, plan.modules)
                result = target.read_text(encoding='utf-8')
                self.assertIn('SplashScreen;->reselect()V', result)
                self.assertEqual('Screen;->height()I' in result, display != 'stock')
                self.assertEqual('BackFixture;->press' in result, back == 'fixture')
                self.assertEqual('mPermissionRequestAttempted' in result, storage == 'jarlpenguin')
                self.assertIn('sImageView', (tree / splash_target).read_text(encoding='utf-8'))

    def test_storage_preserves_upstream_features_and_native_ports(self):
        ports = [f'{name}=jarlpenguin' for name in ('email', 'paint', 'selection', 'signs', 'sounds', 'welcome')]
        for preset in ('split', 'candidate'):
            for others in ([], ports):
                base = providers.resolve(preset, overrides=others)
                plan = providers.resolve(preset, overrides=['storage=jarlpenguin', *others])
                self.assertEqual(plan, providers.resolve(preset, overrides=[*others, 'storage=jarlpenguin']))
                self.assertEqual(plan.enabled, base.enabled)
                self.assertEqual(plan.libraries, base.libraries)
                self.assertEqual(plan.providers, {**base.providers, 'storage': 'jarlpenguin'})
                self.assertEqual(json.loads(plan.report())['omitted_upstream'],
                                 json.loads(base.report())['omitted_upstream'])
                self.assertEqual(plan.hooks['VerdeActivity.onBackPressed()V'], ['back-button=moyai'])
                self.assertEqual(plan.hooks['VerdeActivity.onCreate(Landroid/os/Bundle;)V'],
                                 ['storage=jarlpenguin'])

    def test_launch_retry_preserves_wait_and_storage_choices(self):
        for preset, wait, storage in itertools.product(
                ('split', 'candidate'), ('stock', 'moyai', 'jarlpenguin'), ('stock', 'jarlpenguin')):
            options = [f'gl-wait={wait}', f'storage={storage}']
            base = providers.resolve(preset, overrides=options)
            plan = providers.resolve(preset, overrides=[*options, 'startup-gl=jarlpenguin'])
            self.assertEqual(plan, providers.resolve(preset, overrides=['startup-gl=jarlpenguin', *options]))
            self.assertEqual(plan.providers, {**base.providers, 'startup-gl': 'jarlpenguin'})
            self.assertEqual(plan.enabled, base.enabled - {'startup-gl'})
            self.assertEqual(plan.libraries, base.libraries)
            self.assertEqual(json.loads(plan.report())['modules']['startup-gl']['targets'],
                             ['smali/com/apportable/gl/GLSurfaceView$1.smali'])

    def test_camera_permission_is_independent_of_startup_and_export(self):
        for preset in ('split', 'candidate'):
            for startup in ('stock', 'jarlpenguin'):
                options = [f'storage={startup}']
                base = providers.resolve(preset, overrides=options)
                options.append('camera-permission=jarlpenguin')
                plan = providers.resolve(preset, overrides=options)
                self.assertEqual(plan, providers.resolve(preset, overrides=options[::-1]))
                self.assertEqual(plan.libraries, base.libraries)
                self.assertEqual(plan.enabled, base.enabled)
                self.assertEqual(plan.providers, {**base.providers, 'camera-permission': 'jarlpenguin'})
                self.assertEqual(plan.hooks.keys() - base.hooks.keys(), {
                    'NoodlePermissionGranter.grantPermission(Landroid/app/Activity;ILjava/lang/String;)V'})

    def test_camera_save_keeps_permission_providers_independent(self):
        for preset, storage, permission in itertools.product(
                ('split', 'candidate'), ('stock', 'jarlpenguin'), ('stock', 'jarlpenguin')):
            options = [f'storage={storage}', f'camera-permission={permission}']
            base = providers.resolve(preset, overrides=options)
            options.append('camera-save=jarlpenguin')
            plan = providers.resolve(preset, overrides=options)
            self.assertEqual(plan, providers.resolve(preset, overrides=options[::-1]))
            self.assertEqual(base.enabled, plan.enabled)
            self.assertEqual(base.libraries, plan.libraries)
            self.assertEqual(plan.providers, {**base.providers, 'camera-save': 'jarlpenguin'})
            report = json.loads(plan.report())
            self.assertEqual(report['binary_groups'], json.loads(base.report())['binary_groups']
                             + ['camera-save'])
            self.assertEqual(report['modules']['camera-save']['targets'],
                             ['lib/armeabi-v7a/libApplication.so'])

    def test_welcome_with_independent_webview_fixes(self):
        for insets, rescue in itertools.product((False, True), repeat=2):
            disabled = [feature for feature, enabled in
                        [('webview-insets', insets), ('webview-rescue', rescue)] if not enabled]
            plan = providers.resolve(disable=disabled, overrides=['welcome=jarlpenguin'])
            diff, _, _ = profile.prepare(self.root, plan.enabled, plan.libraries)
            patch = diff.read_bytes()
            self.assertEqual(patch.count(b'Screen;->page('), 2 if insets else 0)
            self.assertEqual(b'Screen;->gone(' in patch, rescue)
            self.assertNotIn(b'Screen;->typed(', patch)
            self.assertNotIn(b'Screen;->shown(', patch)

    def test_webview_orientation_preserves_shared_webview_and_display_choices(self):
        for preset, display, insets, rescue, welcome in itertools.product(
                ('split', 'candidate'), (False, True), (False, True),
                (False, True), ('moyai', 'stock', 'jarlpenguin')):
            disabled = [feature for feature, on in (
                ('display', display), ('webview-insets', insets), ('webview-rescue', rescue)) if not on]
            base_overrides = [f'welcome={welcome}']
            base = providers.resolve(preset, disable=disabled, overrides=base_overrides)
            overrides = [*base_overrides, 'webview-orientation=jarlpenguin']
            plan = providers.resolve(preset, disable=disabled, overrides=overrides)
            self.assertEqual(plan, providers.resolve(preset, disable=disabled, overrides=overrides[::-1]))
            self.assertEqual(plan.enabled, base.enabled)
            self.assertEqual(plan.libraries, base.libraries)
            self.assertEqual(plan.hooks, base.hooks)
            self.assertEqual(plan.providers, {**base.providers, 'webview-orientation': 'jarlpenguin'})
            self.assertEqual(plan.providers['more-games'], 'moyai')
            self.assertEqual(json.loads(plan.report())['modules']['webview-orientation']['targets'],
                             ['AndroidManifest.xml'])

    def test_webview_insets_interactions_and_shared_hook(self):
        hook = 'BlockheadsWebView.onCreate(Landroid/os/Bundle;)V'
        both = ['webview-insets=jarlpenguin', 'welcome=jarlpenguin']
        for preset, orient, welcome, rescue in itertools.product(
                ('split', 'candidate'), ('stock', 'jarlpenguin'),
                ('moyai', 'stock', 'jarlpenguin'), (False, True)):
            disabled = [] if rescue else ['webview-rescue']
            base_opts = [f'webview-orientation={orient}', f'welcome={welcome}']
            base = providers.resolve(preset, disable=disabled, overrides=base_opts)
            opts = [*base_opts, both[0]]
            plan = providers.resolve(preset, disable=disabled, overrides=opts)
            self.assertEqual(plan, providers.resolve(preset, disable=disabled, overrides=opts[::-1]))
            self.assertEqual(plan.enabled, base.enabled - {'webview-insets'})
            self.assertEqual(plan.libraries, base.libraries)
            self.assertEqual(plan.providers, {**base.providers, 'webview-insets': 'jarlpenguin'})
            self.assertEqual(plan.hooks[hook], both if welcome == 'jarlpenguin' else both[:1])
            if preset == 'split' and orient == 'jarlpenguin' and welcome == 'jarlpenguin':
                patch_bytes = profile.prepare(self.root, plan.enabled, plan.libraries)[0].read_bytes()
                self.assertNotIn(b'Screen;->page(', patch_bytes)
                self.assertEqual(b'Screen;->gone(' in patch_bytes, rescue)
        plan = providers.resolve(overrides=both)
        for change in (e for m in plan.modules for e in m.edits):
            path = self.root / change.target
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('ab') as f:
                f.write(change.before.read_bytes())
        edits.apply(self.root, plan.modules)
        self.assertIn(b'PageInsets;->install(', (self.root / (providers.WEBVIEW + '.smali')).read_bytes())
        extra = replace(FIXTURE, hooks=(hook,))
        entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
        with patch.object(providers, 'PROVIDERS', entries):
            for opts in ([BACK, both[0]], [BACK, both[1]], [BACK, *both]):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

    def test_chains_survive_independent_omissions(self):
        features = ('display', 'join-link', 'lan', 'export', 'drawfix')
        for switches in itertools.product((False, True), repeat=len(features)):
            disabled = [f for f, omit in zip(features, switches) if omit]
            plan = providers.resolve(disable=disabled, overrides=[BACK])
            selected = {f'{f}={p}' for f, p in plan.providers.items()}
            for target, chain in providers.CHAINS.items():
                active = [owner for owner in chain if owner in selected]
                self.assertEqual(plan.hooks.get(target, []), active)
            order = profile.libraries(plan.enabled)
            order.insert(order.index('fixes') + 1, 'backfixture')
            self.assertEqual(plan.libraries, order)

    def test_cli_offline_report_and_early_errors(self):
        def cli(*options):
            return subprocess.run([sys.executable, '-B', build.__file__, *options],
                                  cwd=self.root, text=True, capture_output=True)
        report = cli('--show-selection', '--provider', BACK)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(report.stdout, providers.resolve(overrides=[BACK]).report())
        self.assertEqual(cli('--list-patches').stdout.splitlines(),
                         sorted([*profile.FEATURES, 'storage', 'camera-permission', 'camera-save',
                                 'compact-menu', 'music-loop', 'splash', 'webview-orientation']))
        for flags in (['--provider', 'privacy'], ['--provider', 'privacy=fixture'],
                      ['--provider', 'storage=moyai'], ['--profile', 'upstream', '--disable', 'storage'],
                      ['--disable', 'storage', '--provider', 'storage=jarlpenguin'],
                      ['--disable', 'back-button', '--provider', BACK],
                      ['--provider', BACK, '--provider', 'back-button=moyai'],
                      ['--profile', 'upstream', '--provider', BACK],
                      ['--profile', 'candidate', '--provider', BACK],
                      ['--profile', 'candidate', '--disable', 'tls'],
                      ['--profile', 'candidate', '--provider', 'audio-wait=moyai']):
            with self.subTest(flags=flags):
                result = cli('--build', str(self.root), *flags)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn('--apk and --out are required', result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_load_order_and_conflicts(self):
        plan = providers.resolve(overrides=[BACK])
        self.assertEqual(plan.libraries, ['display', 'fixes', 'backfixture', 'lan', 'drawfix', 'exportworld'])
        self.assertEqual(plan.hooks['VerdeActivity.onBackPressed()V'], [BACK])
        for kwargs, error in [
            (dict(library='lan'), 'duplicate library'),
            (dict(after=('exportworld',)), 'cycle'),
            (dict(before=('missing',)), 'anchor'),
            (dict(hooks=('GameView.didBecomeActive',)), 'Conflicting hooks'),
            (dict(hooks=('EvolutionViewController.drawFrame',)), 'Conflicting hooks'),
            (dict(requires=('display=stock',)), 'requirements'),
            (dict(conflicts=('export=moyai',)), 'conflicts'),
            (dict(sources=()), 'Incomplete'),
            (dict(sources=(self.root / 'missing.c',)), 'Missing provider input'),
        ]:
            with self.subTest(kwargs=kwargs), patch.object(providers, 'PROVIDERS', (replace(FIXTURE, **kwargs),)):
                with self.assertRaisesRegex(ValueError, error):
                    providers.resolve(overrides=[BACK])

    def test_shared_activity_and_switching_back(self):
        for disabled in ([], ['display'], list(native.FEATURES)):
            original = None
            for choice in ('moyai', 'stock', 'fixture', 'moyai'):
                plan = providers.resolve(disable=disabled, overrides=[f'back-button={choice}'])
                diff, sources, java = profile.prepare(self.root, plan.enabled, plan.libraries)
                target = FIXTURE.edits[0].target
                path = self.root / target
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(apply(diff.read_bytes())[target])
                edits.apply(self.root, plan.modules)
                content = path.read_bytes()
                screen = next(f for f in java if f.name == 'Screen.java').read_bytes()
                self.assertEqual(content.count(b' onBackPressed()V'), int(choice != 'stock'))
                self.assertEqual(b'BackFixture;->press' in content, choice == 'fixture')
                self.assertEqual(b'->moveTaskToBack' in content, choice == 'moyai')
                self.assertEqual(b'Screen;->height()I' in content, 'display' not in disabled)
                self.assertEqual(screen.count(b'"backfixture"'), int(choice == 'fixture'))
                self.assertIn(b'root = v;', screen)
                self.assertIn(b'game = a;', screen)
                if choice == 'moyai':
                    state = (content, screen, [p.read_bytes() for p in sources])
                    if original is None:
                        original = state
                    self.assertEqual(original, state)

    def test_native_replacement_removes_registration_and_coupled_hunks(self):
        for feature, marker, smali in (('welcome', b'origWelcome', b'Screen;->typed('),
                                        ('join-link', b'origLink', b'+                <data android:scheme="blockheads"')):
            # Synthetic module: only exercise the resolver and upstream composer.
            module = replace(FIXTURE, feature=feature, hooks=(), edits=())
            with patch.object(providers, 'PROVIDERS', (module,)):
                plan = providers.resolve(overrides=[feature + '=fixture'])
            diff, sources, _ = profile.prepare(self.root, plan.enabled, plan.libraries)
            fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
            registration = (native.PARTS / (feature + '.inc')).read_bytes().split(native.INSTALL)[1]
            self.assertNotIn(registration, fixes)
            self.assertNotIn(marker, fixes)
            self.assertNotIn(smali, diff.read_bytes())
            self.assertIn(b'origAlert', fixes)

    def test_cache_covers_module_inputs_and_flags(self):
        args = SimpleNamespace(java=self.root, apk=self.root / 'original.apk', build=self.root,
                               prefer64=False, profile='split')
        args.apk.touch()
        (self.root / 'toolchains/llvm/prebuilt/host').mkdir(parents=True)
        header = self.root / 'test.h'
        header.touch()
        plan = providers.resolve(disable=['adaptive-icon'], overrides=[BACK])
        plan.modules = [replace(FIXTURE, headers=(header,))]
        diff, sources, _ = profile.prepare(self.root, plan.enabled, plan.libraries)

        def build_once():
            build.patch_game(args, diff, sources, plan.enabled, plan).touch()

        with patch.object(build, 'NDK', self.root), patch.object(build, 'run'), \
                patch.object(build.edits, 'apply') as apply_edits, patch.object(build.binary, 'apply'), \
                patch.object(providers.profile, 'ROOT', Path(profile.ROOT.anchor)):
            build_once()
            build_once()
            self.assertEqual(apply_edits.call_count, 1)
            header.write_text('#define TEST 1')
            build_once()
            self.assertEqual(apply_edits.call_count, 2)
            plan.modules = [replace(plan.modules[0], cflags=('-Wall',))]
            build_once()
            self.assertEqual(apply_edits.call_count, 3)

    def test_music_interactions_and_load_order(self):
        active, background = 'GameView.didBecomeActive', 'GameView.didEnterBackground'
        reset = 'MainMenuUI.selectMostRecentlyPlayedWorld'
        exit_world = 'GameView.actuallyDoExitWorldRightNowReallyNow'
        loop_hook = 'AudioPlayer.setNumberOfLoops(II)V'
        for preset, lan, sel, snd, loop in itertools.product(
                ('split', 'candidate'), ('moyai', 'stock'), ('moyai', 'jarlpenguin', 'stock'),
                ('moyai', 'jarlpenguin', 'stock'), ('stock', 'jarlpenguin')):
            opts = [f'lan={lan}', f'selection={sel}', f'sounds={snd}', 'music=jarlpenguin', f'music-loop={loop}']
            with self.subTest(preset=preset, opts=opts):
                plan = providers.resolve(preset, overrides=opts)
                self.assertEqual(plan, providers.resolve(preset, overrides=opts[::-1]))
                libs = plan.libraries
                prior = libs[:libs.index('audiofix')]
                self.assertIn('fixes', prior)
                self.assertEqual(libs[libs.index('audiofix') + 1], 'drawfix')
                self.assertEqual('lan' in libs, lan == 'moyai')
                self.assertEqual('lan' in prior, lan == 'moyai')
                self.assertEqual('worldselectionfix' in prior, sel == 'jarlpenguin')
                self.assertEqual('sfxexitfix' in prior, snd == 'jarlpenguin')
                baseline = providers.resolve(preset, overrides=opts[:3])
                for hook in (active, background):
                    self.assertEqual(plan.hooks[hook], baseline.hooks.get(hook, []) + ['music=jarlpenguin'])
                self.assertEqual(plan.hooks.get(reset), None if sel == 'stock' else [f'selection={sel}'])
                self.assertEqual(plan.hooks.get(exit_world), None if snd == 'stock' else [f'sounds={snd}'])
                self.assertEqual(plan.hooks.get(loop_hook), ['music-loop=jarlpenguin'] if loop == 'jarlpenguin' else None)

        no_lan = providers.resolve(overrides=['lan=stock', 'music=jarlpenguin'])
        _, _, java = profile.prepare(self.root, no_lan.enabled, no_lan.libraries)
        screen = next(f for f in java if f.name == 'Screen.java').read_bytes()
        self.assertIn(b'"fixes", "audiofix", "drawfix"', screen)

    def test_music_rejects_unreviewed_hooks(self):
        active, background = 'GameView.didBecomeActive', 'GameView.didEnterBackground'
        loop_hook = 'AudioPlayer.setNumberOfLoops(II)V'
        for hook, opts in ((active, [BACK]), (background, [BACK]), (active, [BACK, 'music=jarlpenguin']),
                           (background, [BACK, 'music=jarlpenguin']), (loop_hook, [BACK, 'music-loop=jarlpenguin'])):
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

    def test_paint_preserves_lifecycle_and_audio(self):
        for preset, wait, startup, lan in itertools.product(
                ('split', 'candidate'), ('stock', 'moyai', 'jarlpenguin'),
                ('stock', 'moyai', 'jarlpenguin'), ('stock', 'moyai')):
            opts = [f'gl-wait={wait}', f'startup-gl={startup}', f'lan={lan}', 'music=jarlpenguin']
            with self.subTest(preset=preset, opts=opts):
                base = providers.resolve(preset, overrides=opts)
                plan = providers.resolve(preset, overrides=[*opts, 'paint=jarlpenguin'])
                self.assertEqual(plan, providers.resolve(preset, overrides=['paint=jarlpenguin', *opts]))
                self.assertEqual(plan.providers, {**base.providers, 'paint': 'jarlpenguin'})
                self.assertEqual(plan.enabled, base.enabled - {'paint'})
                libs = base.libraries.copy()
                libs.insert(libs.index('lan' if lan == 'moyai' else 'audiofix'), 'paintmixfix')
                self.assertEqual(plan.libraries, libs)
                self.assertEqual([m for m in plan.modules if m.feature != 'paint'], base.modules)

    def test_paint_rejects_unreviewed_hooks(self):
        render = 'PaintMixUI.render:translation:pinchScale:'
        set_wb = 'PaintMixUI.setWorkbench:blockhead:craftableItemObject:'
        update_mix = 'PaintMixUI.updateMix'

        for hook, opts in ((render, [BACK]), (render, [BACK, 'paint=jarlpenguin']),
                           (set_wb, [BACK, 'paint=jarlpenguin']), (update_mix, [BACK])):
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with self.subTest(hook=hook, opts=opts), patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

    def test_display_adapter_interactions_and_validation(self):
        draw_frame = 'EvolutionViewController.drawFrame'
        for preset, link in itertools.product(('split', 'candidate'), ('moyai', 'jarlpenguin', 'stock')):
            base = providers.resolve(preset, overrides=[f'join-link={link}'])
            opts = ['display=jarlpenguin', f'join-link={link}']
            with self.subTest(preset=preset, link=link):
                plan = providers.resolve(preset, overrides=opts)
                self.assertEqual(plan, providers.resolve(preset, overrides=opts[::-1]))
                self.assertEqual(plan.providers['display'], 'jarlpenguin')
                self.assertIn('display', plan.enabled)
                self.assertEqual(plan.libraries, base.libraries)
                self.assertEqual(plan.hooks[draw_frame],
                                 ['display=jarlpenguin', 'join-link=moyai'] if link == 'moyai'
                                 else ['display=jarlpenguin'])
                for hook, owners in plan.hooks.items():
                    if hook != draw_frame and 'display=moyai' in base.hooks.get(hook, []):
                        self.assertEqual(owners, ['display=jarlpenguin'])
                self.assertNotIn('display', json.loads(plan.report())['omitted_upstream'])
                self.assertEqual(json.loads(plan.report())['modules']['display']['adapts'], 'display')

        for hook, opts in ((draw_frame, [BACK, 'display=jarlpenguin']),
                           (draw_frame, [BACK, 'display=jarlpenguin', 'join-link=moyai']),
                           ('UIScreenMode.scale', [BACK, 'display=jarlpenguin'])):
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

        adapter = providers.DISPLAY
        for mutated in (replace(adapter, headers=()),
                        replace(adapter, library='display'),
                        replace(adapter, hooks=('UIScreenMode.scale',)),
                        replace(adapter, headers=(self.root / 'missing.h',))):
            entries = tuple(mutated if p == adapter else p for p in providers.PROVIDERS)
            with patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaises(ValueError):
                    providers.resolve(overrides=['display=jarlpenguin'])
        with patch.object(providers, 'PROVIDERS', (*providers.PROVIDERS, adapter)):
            with self.assertRaisesRegex(ValueError, 'Unknown or duplicate provider'):
                providers.resolve(overrides=['display=jarlpenguin'])

        def cli(*options):
            return subprocess.run([sys.executable, '-B', build.__file__, *options],
                                  cwd=self.root, text=True, capture_output=True)
        self.assertEqual(cli('--show-selection', '--provider', 'display=jarlpenguin').stdout,
                         providers.resolve(overrides=['display=jarlpenguin']).report())
        for flags in (['--profile', 'upstream', '--provider', 'display=jarlpenguin'],
                      ['--disable', 'display', '--provider', 'display=jarlpenguin'],
                      ['--provider', 'display=jarlpenguin', '--provider', 'display=moyai']):
            self.assertEqual(cli('--build', str(self.root), *flags).returncode, 2)

    def test_compact_menu_chain_and_load_order(self):
        init = 'LoadWorldUI.initWithDelegate:windowInfo:cache:cloudInterface:'
        world = 'LoadWorldUI.currentWorldChanged:'
        window = 'LoadWorldUI.windowInfoChanged:'
        compact = 'compact-menu=jarlpenguin'
        self.assertNotIn('compact-menu', providers.resolve('upstream').providers)
        self.assertEqual(providers.resolve('split').providers['compact-menu'], 'stock')
        self.assertEqual(providers.resolve('candidate').providers['compact-menu'], 'stock')
        self.assertIn('load_window(self, sel("windowInfoChanged:"),',
                      (profile.PATCHES / 'lan.c').read_text(encoding='utf-8'))

        # Verify opt-in only changes Screen.java, leaving fixes.c and game.patch identical.
        def prepare(plan):
            patch, sources, java = profile.prepare(self.root, plan.enabled, plan.libraries)
            fixes = next(p for p in sources if p.name == 'fixes.c').read_bytes()
            screen = next(p for p in java if p.name == 'Screen.java').read_bytes()
            return fixes, patch.read_bytes(), screen

        for preset in ('split', 'candidate'):
            base = providers.resolve(preset)
            plan = providers.resolve(preset, overrides=[compact])
            module, = plan.modules
            self.assertEqual(module.library, 'compactmenu')
            self.assertEqual(module.sources, (profile.PATCHES / 'integration/compact-menu/compactmenu.c',))
            self.assertEqual(module.headers, (profile.PATCHES / 'objc.h',))
            self.assertEqual(module.initialization, ('JNI_OnLoad',))
            self.assertEqual((module.after, module.before), (('fixes',), ('lan',)))
            base_out, port_out = prepare(base), prepare(plan)
            self.assertEqual(port_out[:2], base_out[:2])
            self.assertEqual(port_out[2].replace(b'"compactmenu", ', b''), base_out[2])

        # Verify actual load order and windowInfoChanged: owner chain across omissions.
        combos = [
            ('split', lan, exp, draw)
            for lan, exp, draw in itertools.product(('moyai', 'stock'), repeat=3)
        ] + [
            ('candidate', lan, 'moyai', 'moyai')
            for lan in ('moyai', 'stock')
        ]
        for preset, lan, exp, draw in combos:
            opts = [f'lan={lan}', f'export={exp}', f'drawfix={draw}', 'selection=jarlpenguin', compact]
            with self.subTest(preset=preset, opts=opts):
                plan = providers.resolve(preset, overrides=opts)
                self.assertEqual(plan, providers.resolve(preset, overrides=opts[::-1]))
                idx = plan.libraries.index('compactmenu')
                self.assertLess(plan.libraries.index('fixes'), idx)
                if lan == 'moyai':
                    self.assertLess(idx, plan.libraries.index('lan'))
                    # Direct call from LAN's options() invokes origLoadWindow -> compactmenu.
                    self.assertLess(plan.hooks[window].index(compact), plan.hooks[window].index('lan=moyai'))
                if draw == 'moyai':
                    self.assertLess(idx, plan.libraries.index('drawfix'))
                if exp == 'moyai':
                    self.assertLess(idx, plan.libraries.index('exportworld'))
                expected = [o for o, on in ((compact, True),
                                            ('lan=moyai', lan == 'moyai'),
                                            ('export=moyai', exp == 'moyai')) if on]
                self.assertEqual(plan.hooks[window], expected)
                self.assertEqual(plan.hooks[init], [compact])
                self.assertEqual(plan.hooks[world], [compact])

        omitted = providers.resolve(disable=['lan', 'export', 'drawfix', *native.FEATURES], overrides=[compact])
        self.assertEqual(omitted.libraries, ['display', 'compactmenu'])

        for hook, opts in (
                (window, [BACK]),
                (window, [BACK, 'lan=stock']),
                (window, [BACK, 'export=stock']),
                (window, [BACK, compact]),
                (window, [BACK, 'lan=stock', compact]),
                (window, [BACK, 'export=stock', compact]),
                (init, [BACK, compact]),
                (world, [BACK, compact])):
            extra = replace(FIXTURE, hooks=(hook,))
            entries = tuple(extra if p == FIXTURE else p for p in providers.PROVIDERS)
            with self.subTest(hook=hook, opts=opts), patch.object(providers, 'PROVIDERS', entries):
                with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                    providers.resolve(overrides=opts)

        fake_compact = replace(FIXTURE, feature='compact-menu', hooks=(window,))
        entries = tuple(fake_compact if p.feature == 'compact-menu' else p for p in providers.PROVIDERS)
        with patch.object(providers, 'PROVIDERS', entries):
            with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                providers.resolve(overrides=['compact-menu=fixture'])

        late = replace(module, after=('exportworld',), before=())
        entries = tuple(late if p == module else p for p in providers.PROVIDERS)
        with patch.object(providers, 'PROVIDERS', entries):
            with self.assertRaisesRegex(ValueError, 'Conflicting hooks'):
                providers.resolve(overrides=[compact])

    def test_jni_ownership(self):
        method = ('fixture/BackFixture', 'ready', [], 'Z')
        lib = 'libbackfixture.so'
        symbol = 'Java_fixture_BackFixture_ready'
        ok = {lib: {'JNI_OnLoad', symbol}}
        build.check_bindings([FIXTURE], [], [method], ok, {lib})
        ctor = replace(FIXTURE, initialization=('constructor',))
        build.check_bindings([ctor], [], [method], {lib: {symbol}}, {lib})
        with self.assertRaisesRegex(ValueError, 'constructor'):
            build.check_bindings([FIXTURE], [], [method], ok, set())
        for methods, exports in (([], ok), ([method], {lib: {symbol}}),
                                 ([method], {lib: {'JNI_OnLoad'}}),
                                 ([method], {lib: {'JNI_OnLoad', symbol, 'Java_unknown'}}),
                                 ([method], {**ok, 'other.so': {symbol}})):
            with self.assertRaises(ValueError):
                build.check_bindings([FIXTURE], [], methods, exports, {lib})
        build.check_classes(Counter(stock=2), Counter(stock=2, helper=1))
        for classes in (Counter(stock=3), Counter(helper=2)):
            with self.assertRaisesRegex(ValueError, 'Duplicate DEX'):
                build.check_classes(Counter(stock=2), classes)
