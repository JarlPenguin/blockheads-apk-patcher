# Selecting and verifying patches

The baseline is Moyai's 1.7.6 patcher at `e7ec883`. The default `split` profile enables every upstream change. It still requires the exact 1.7.6 APK specified in the [build instructions](README.md#build-it). The fragments under `patches/upstream/` come from this project's `patches/game.patch` and `patches/fixes.c`. The [upstream licence and required notice](LICENSE.md) apply.

## Offline checks

Run from the repository root with Python 3.10+ and Git. The basic checks need no APK, Android SDK, JDK or Python dependencies. The sign paste, email rewrite, music recovery, paint mixer, world selection and join link hook tests also run when a host `cc` is available. With `smali`, `enjarify`, `java` and `javac` on `PATH`, the JVM tests exercise the welcome helpers with a simulated server echo and the storage request with simulated Android callbacks.

```sh
python build_split.py --list-patches
python build_split.py --verify-patches
python -m unittest discover -s tests -p "test_*.py" -v
```

Verification reconstructs `game.patch` and `fixes.c` byte for byte, checks the source lists and Java loader, and checks the 14 binary edits against a digest of the original ordered table. The tests also run `git apply` on files reconstructed from the original diff context, and exercise the binary edits on synthetic libraries. Those checks cannot establish runtime compatibility.

## Compare two builds

After installing the [build dependencies](README.md#build-it), run both profiles with the same APK, toolchain and ABI options:

```sh
python build_split.py --apk The_Blockheads-1.7.6.apk --profile upstream --build build/upstream --out upstream.apk
python build_split.py --apk The_Blockheads-1.7.6.apk --profile split --build build/split --out split.apk
python compare.py upstream.apk split.apk
```

`upstream` reads the original combined diff, C files and Java sources directly. Both profiles use the same grouped binary edits and translator. `compare.py` checks uncompressed APK entries excluding signatures. For an independent baseline, also compare against an APK built from an unmodified `e7ec883` checkout.

## Select features

Use `--disable NAME` once per feature to omit from a split build. For example, to test the original paused OpenAL polling, audio service wait and run-loop behavior:

```sh
python build_split.py --apk The_Blockheads-1.7.6.apk --out experiment.apk --disable paused-audio --disable audio-wait --disable run-loop
```

These switches are for experiments. Disabling fonts can bring back crashes on newer Android releases; disabling `drawfix` can break emulator rendering. Keep `startup-gl`, `gl-wait` and `pause` together until you have tested loading and background transitions on the target device. `--profile upstream` rejects `--disable`.

| Switch names | Scope |
|---|---|
| `adaptive-icon`, `audio-capture`, `fragile-user-data` | Icon XML and PNG copy, playback capture, uninstall data prompt |
| `target-sdk`, `cleartext-traffic` | Target SDK 28 and explicit cleartext allowance, separately |
| `display` | Activity configuration, splash dimensions, main window and dialog cutouts, display listener and native display hooks |
| `back-button`, `loader-exit` | Move the task to the background on Back; terminate the process when `BackgroundLibraryLoader.onDestroy()` runs with `isLoaded()` false |
| `pause`, `gl-wait`, `startup-gl` | Remove the pause interrupt and splash exit; bound the surface wait; retry context creation and pump messages |
| `run-loop`, `audio-wait`, `paused-audio` | Guard run-loop work, skip the audio-service wait, reduce paused OpenAL polling |
| `webview-insets`, `webview-rescue` | Instructions and server welcome: cutout and keyboard layout; handle renderer loss |
| `webview-orientation` | Optional `BlockheadsWebView` orientation and `screenSize` manifest change; defaults to stock |
| `export` | Export button, activity, launcher shortcut, strings and database reader |
| `storage` | Optional post-splash write permission request; defaults to stock |
| `camera-permission` | Optional camera item storage request; defaults to stock |
| `camera-save` | Optional camera item save confirmation based on PNG write success; defaults to stock |
| `lan`, `drawfix` | LAN hooks and Java NSD helper; emulator vertex-array workaround |
| `join-link`, `welcome` | Each controls both its native hooks and its manifest or WebView changes |
| `music`, `music-loop` | Music recovery after leaving the game and an independent menu loop fix |
| `sounds`, `privacy`, `selection`, `email`, `paint`, `signs`, `more-games` | Remaining individual hooks in `libfixes.so`; disabling `more-games` restores the original button |
| `fonts`, `server-directory`, `world-credit`, `tls` | Font handling, directory redirect and search, credit prompts, TLS 1.2 |

The ABI declarations, `Screen.start` and `Screen.fixes` stay in place. LAN uses the activity reference from `Screen.start` even when `display` is off. The welcome page's own cutout handling belongs to `webview-insets`. Disabling all features still leaves the translation infrastructure.

### Shared manifest settings

`split` and `candidate` keep Moyai's four edits by default. They already cover the changes in JarlPenguin's `audio-record-keep-saves.patch` and `bump-target-sdk.patch`. Each switch is independent. Disabling an application attribute removes it, leaving Android's default in effect.

| Switch | Default build | With `--disable` |
|---|---|---|
| `audio-capture` | `allowAudioPlaybackCapture="true"` lets authorized recording apps [capture eligible game playback](https://developer.android.com/media/platform/av-capture) on Android 10+. It grants no microphone permission. | Targets 27 and 28 both default to restricting capture by other ordinary apps. |
| `fragile-user-data` | `hasFragileUserData="true"` lets Android 10+ offer to keep local app data during uninstall. The prompt depends on the uninstaller. | The game makes no request for that prompt. |
| `target-sdk` | Target SDK 28. | Return to the game's target SDK 27. |
| `cleartext-traffic` | `usesCleartextTraffic="true"` permits unencrypted traffic in clients that honor the app policy. | With this manifest, Android 9+ defaults to blocking cleartext at target 28 and permitting it at target 27. |

**Protect your saves.** The uninstall prompt does not create a backup, export worlds, or migrate them between differently signed APKs. The original APK lacks this flag and the patcher's export feature. Uninstalling it can delete your worlds. For patched builds, keep your signing key and [export worlds](README.md#export-a-world) before uninstalling. The patcher provides no world import.

The translator keeps `multiArch="true"`. `--prefer64` removes the `use32bitAbi="true"` preference. Apportable's `abi_list` lists `armv7a arm64-v8a x86_64` in both modes. Check the APK's `lib/` directories for the actual payload: ARMv7 and ARM64 are always included, and `--x86` adds x86-64.

## Choose an implementation

`--provider FEATURE=NAME` selects one owner for the entire feature. `moyai` uses the existing implementation; `stock` omits its edits and is equivalent to `--disable FEATURE`. A feature can be specified only once. `upstream` rejects all overrides.

Inspect a selection without an APK or SDK:

```sh
python build_split.py --show-selection
python build_split.py --profile candidate --show-selection
python build_split.py --provider back-button=fixture --show-selection
```

Each build writes this JSON to `<build>/selected/selection.json`. It lists providers, omitted upstream features, binary groups, library order, hook owners, and selected modules with their inputs and requirements. The report describes the requested build. Successful packaging and runtime checks are separate steps.

`candidate` is an **experimental baseline**. It keeps `paused-audio`, `audio-wait` and `run-loop` at stock and requires Moyai's `server-directory`, `more-games`, `tls`, `world-credit`, `fonts`, `export` and `drawfix`. Everything else starts at the full control setting. For experiments outside those constraints use `split`. **Restore the full control** with `--profile split` and no `--provider` or `--disable` options.

### Display scale

Both presets use `display=moyai`. Moyai adjusts the scale to try to fit at least 320 × 480 points. `--provider display=jarlpenguin` uses the [full display's short edge](patches/jarlpenguin/display/scale.h) in pixels divided by its width in whole dp. It keeps that scale when a split-screen divider moves. The game still sees the current window's exact pixels and cutout margins. Small panes can clip controls.

The port privately classifies displays from 600 dp as tablets. On phones it limits the short edge to about 414 game points, below the game's 415-point threshold. This keeps the inventory at the bottom in portrait, even when it takes more than 4× scaling. Landscape can use the right edge. The global UIKit tablet flag stays unset so Android keeps its ordinary photo picker.

The first valid measurement sets the scale. A change in the full display's `densityDpi` refreshes it. Resizing the pane, rotating or changing the cutout insets alone leaves the scale unchanged. A different physical resolution at the same density also keeps the previous scale until restart.

The [adapter](patching/display.py) changes only generated copies of `Screen.java` and `display.c`. Both choices use Moyai's window flags, orientation handling, framebuffer repair and single `libdisplay.so` at the same loader position. `--disable display` removes that entire set, including the activity and dialog edits.

### Launch artwork

`--provider splash=jarlpenguin` selects [dynamic splash artwork](patches/jarlpenguin/splash/) independently of gameplay scale. Stock starts with `Default-568h@2x.png`. The port prefers landscape iPad artwork in landscape. In portrait it uses iPad art from a configured smallest width of 600 dp and phone art below that. Above 160 dpi it prefers the high-resolution variant.

While the splash is attached, a configuration change checks the filename again. The original port redraws only when that name changes. It fits the image to the width and centers it vertically, so wide windows can still crop it. The port leaves orientation requests and sensor handling alone. Both presets default to `splash=stock`; `--disable splash` restores that choice.

### Short world-selection windows

`--provider compact-menu=jarlpenguin` enables a [local 1.7.6 fix](patches/integration/compact-menu/compactmenu.c). Both presets default to `compact-menu=stock`. In the wide layout (both dimensions at least 415 points), Play needs 324 points below the center. If it crosses the bottom safe edge, use the game's compact frames for Play, Options, character previews, names and the disabled-world message.

The stacked arrangement needs 232 points below center. With less height, use side-by-side controls if both sides have 230 points free and there's room for the 160-point preview extent below center. If neither fits, the stacked version can still clip. The fix leaves the gameplay scale and inventory alone.

Inspect all three choices together:

```sh
python build_split.py --profile candidate --provider display=jarlpenguin --provider splash=jarlpenguin --provider compact-menu=jarlpenguin --show-selection
```

### GL startup and temporary activities

`split` and `candidate` default to `startup-gl=moyai`. At launch, if the primary EGL context is missing, Moyai schedules another attempt in 100 ms. After launch, each game tick waits for an EGL surface, processing Android messages between attempts. The game can handle a window message while its native timers are still waiting for the tick to finish.

`--provider startup-gl=jarlpenguin` keeps [Moyai's 100 ms launch retry](patches/jarlpenguin/startup-gl/). After launch it follows JarlPenguin's approach: the game calls `readySurface()` once per tick. Pair it with a timed `gl-wait` so native timers can run while the surface is missing:

| `gl-wait` | When the surface is unavailable |
|---|---|
| `moyai` (default) | Wait once for up to 50 ms. A wake or interrupt also returns from the call. |
| `jarlpenguin` | [Recheck on each wake or interrupt](patches/jarlpenguin/gl-wait/) until ready or the 16 ms deadline expires. This leaves the size callback and Android's creation and destruction waits unchanged. |
| `stock` | Wait indefinitely until ready. This can block the game loop even with `startup-gl=jarlpenguin`. |

Neither timed wait adds a delay when the surface is ready. The deadlines apply to the wait inside `readySurface()`. Acquiring the lock and driver calls can take longer. With `startup-gl=moyai`, both waits still repeat inside the same tick. `--disable startup-gl` removes the launch retry as well, which can let native startup proceed without a context when paired with a timed wait.

```sh
python build_split.py --provider startup-gl=jarlpenguin --provider gl-wait=jarlpenguin --show-selection
```

Compare the default, the launch-only override and then both overrides during multiplayer photo selection. Check the connection, first frame, painting and controls after both selection and cancellation. Graphics work can run while the surface is absent, and shorter waits can increase wakeups. Device testing is pending. Omit both overrides to restore Moyai's behavior.

### Paint mixer

`split` and `candidate` default to `paint=moyai`. When the mixer updates without a current OpenGL context, Moyai schedules one more `updateMix` at the next draw. That can restore the photo previews. It leaves the background and arrow alone. Use `--disable paint` for stock behavior.

`--provider paint=jarlpenguin` selects [JarlPenguin's mixer hooks](patches/jarlpenguin/paint/paintmixfix.c) independently of `startup-gl` and `gl-wait`. The hooks check for a current context after item selection and before drawing. In 1.7.6 the background and arrow have no HD copies. The fork reloads them through the game's normal image loader and keeps the same cache entries and HD setting.

The hooks rebuild invalid photo previews only while using the easel. The first repair runs as soon as a context is current. Files and previews retry independently on the first draw at least 100, 200, 400 and then 500 ms after successive failures. The delay stays at 500 ms until recovery. Each panel tracks its own retries and a new item clears both delays.

Test the first photo in a world, a second photo, cancellation and changing pigments with HD on and off. Compare the panel background, arrow, source and mixed previews. The painting on the easel in the world uses a different texture. This option leaves it alone.

### Email invitations

`--provider email=jarlpenguin` selects [JarlPenguin's invitation fix](patches/jarlpenguin/email/mailinvitefix.c) in `split` or `candidate`. Both presets default to Moyai's `ShareUI` implementation. Use `--disable email` for the stock behavior.

The replacement handles both `ShareUI` and `LoadWorldUI` through `+[NSURL URLWithString:]`. It matches the game's invitation email template, inserts the missing “to” in “device to join” and percent-encodes the entire join link inside the body. The subject, Copy action and unrelated URLs stay on their original paths. `Screen.fixes` loads `libmailinvitefix.so` once. See the [source record](patches/integration/README.md).

The game opens an `ACTION_VIEW` intent. The receiving app's parser matters: in an Android 15 host test, `android.net.MailTo.parse` decoded the query before splitting fields and still truncated the link. A parser that splits the encoded fields first recovered the whole link. For each screen, compare an unsent draft with Copy in the target mail app. Check both `ip`/`port` and `id` links, including a name with existing percent escapes.

### World selection

`--provider selection=jarlpenguin` loads [JarlPenguin's world selection fix](patches/jarlpenguin/selection/worldselectionfix.c) through `Screen.fixes`. It suppresses every call to `MainMenuUI.selectMostRecentlyPlayedWorld`. Both `split` and `candidate` default to Moyai's guard, which suppresses the reset only during `GameView.didBecomeActive`. Use `--disable selection` for stock behavior.

The only caller found in 1.7.6 is the resume path. The menu initializer already sets the initial selection and scroll position. On resume, `gameSavesChanged` updates the titles and releases the preview before the reset would discard the user's navigation. The port leaves both that refresh and `GameView.didBecomeActive` untouched. Recheck callers when changing game versions.

On native and translated Android, check cold starts with and without saves. Select an older world or open Create, Join or Options, then return from Home, lock and rotation. Check the selected world and preview after adding or deleting a save, and confirm an external join link still opens its intended destination.

### Sign editor

`--provider signs=jarlpenguin` selects the [1.7.5 sign port](patches/jarlpenguin/signs/) in `split` or `candidate`. Both presets still use Moyai by default. See the [source record and distribution caveats](patches/integration/README.md).

The port replaces all three upstream sign hooks with a single `libsignfix.so` loaded after `fixes` and before `lan`. It preserves case, wraps at 130 bitmap-font units, and skips unchanged text writes only for marked sign prompts. During sign creation a JNI query enables horizontal centering, proportional side padding and linear/subpixel text measurement.

For multiline pastes the sign getter searches for a prefix that wraps to at most three lines. It uses the bundled Foundation's composed-character boundaries and the game's 130-unit wrapper. It checks at most 1,024 UTF-16 units, makes at most 13 wrapper calls and invokes the prompt callback once per getter call. This cap also applies to existing text. The search assumes longer prefixes generally need at least as many lines; it can discard extra text if the wrapper reflows words differently. Test four-line pastes, long words, emoji and combining marks on a disposable sign.

Use `--disable signs` for the stock comparison and `--profile split` without overrides to restore the control. Test 32 and 33 lowercase `l`s, edits during composition, save/reopen, and an unrelated prompt on both native and translated Android before adopting a new default.

### Music recovery and looping

`split` and `candidate` default to `music=moyai` and `music-loop=stock`. Select either option independently or use both:

```sh
python build_split.py --provider music=jarlpenguin --provider music-loop=jarlpenguin --show-selection
```

- `music=moyai` remembers the playing track and loop flag on deactivation. It uses the game's saved stop time on return. `--disable music` leaves the stock restart method empty.
- `music=jarlpenguin` loads [JarlPenguin's recovery hooks](patches/jarlpenguin/music/audiofix.c). They capture the playing track's position before teardown and skip a track being replaced or faded out. This fork accepts 0 ms so a track interrupted just as it starts can resume from the beginning. A multiplayer disconnect can request menu music after Android's pause sweep. The port defers that new request until return, superseding the old world track.
- `music-loop=jarlpenguin` changes [one Android player check](patches/jarlpenguin/music-loop/). The menu sends `999` for repeat and world playback uses `0`. Stock loops only for `-1`. The port loops indefinitely for **any nonzero count**, including any future finite repeat request. Use `--disable music-loop` to restore stock looping.

Both recovery providers allow game music when another app was playing at launch. They use the game's own player and music slider. Sound effects, paused OpenAL polling and the audio service wait remain independent. On Android, check natural track end, mute, rapid Home and return, and leaving a server. A fade completing between deactivation and background entry can still start a track before the port begins deferring requests.

### World-exit sound effects

`--provider sounds=jarlpenguin` selects [JarlPenguin's exit hook](patches/jarlpenguin/sounds/sfxexitfix.c) in `split` or `candidate`. Both presets default to Moyai's cleanup of looping `loadedSounds`. Use `--disable sounds` for stock behavior. The separate `music` and `paused-audio` switches are unchanged.

The replacement retains the four weather sources before the original exit runs. Afterward it stops cached effects, including one-shots and both multi-sound collections, and marks the weather sources paused so a new world can resume them. This covers every effect in those caches, including any UI effect started during exit. The MP3 player is separate. Check menu audio and immediate re-entry after ordinary and disconnect-driven exits before changing defaults.

The [original source](patches/integration/README.md) describes its 1.7.5 loader. Here `Screen.fixes` loads `libsfxexitfix.so` once via the provider registry. No separate smali patch is needed.

### Startup storage permission

`--provider storage=jarlpenguin` enables the [post-splash request](patches/jarlpenguin/storage/) in `split` or `candidate`. Both default to `storage=stock`, equivalent to `--disable storage`. There is no `storage=moyai` implementation.

Stock 1.7.6 only asks during startup if expansion metadata is present and the release starts with `6.0.1`. The pinned APK lacks that metadata. The port starts the game without waiting for permission. On API 23 and later, after `SplashScreen.hide`, a focused game window triggers one check per eligible activity instance. If `WRITE_EXTERNAL_STORAGE` is missing, the activity requests it. Grant, denial and cancellation cannot start the game again. Recreating the activity resets the one-shot flag.

The existing denial toast incorrectly names **FRAMED2**. This port preserves the original result handling apart from the duplicate startup calls. It adds no manifest permissions and leaves the camera item's separate request and document-picker export unchanged. Verify grant, refusal, cancellation, focus changes and actual storage access on Android before changing defaults.

### Camera item permission

`--provider camera-permission=jarlpenguin` enables the [camera permission helper](patches/jarlpenguin/camera-permission/) independently of `storage` in `split` or `candidate`. Use `--disable camera-permission` to restore stock. This is a new 1.7.6 repair; see the [source record](patches/integration/README.md).

When the game needs `WRITE_EXTERNAL_STORAGE`, Android can reject its anonymous Fragment before it starts. The replacement uses a public Fragment, preserves the game's explanation and returns the result through the original JNI method. Repeated taps share one pending request. Rotation retains it; a fresh process discards the previous session's request. Cancel, Back and an empty result count as denial. Android can still suppress a prompt after repeated denials. Granting permission does not capture a new frame. Use the item again to take a photo.

Check with and without the startup request, including denial followed by OK, cancellation, rotation, permanent denial, a Settings grant and revocation. Verify that no extra dialog appears on resume. The game captures its own screen; this requires no Android `CAMERA` permission. The optional host test runs during Python discovery with `CAMERA_TEST_CLASSPATH` set to a JUnit 4 / Robolectric 4.16 classpath including Android 15 `android-all`, its test dependencies and AndroidX test AAR classes. It intercepts the outgoing system intent and simulates results.

### Camera item save feedback

`--provider camera-save=jarlpenguin` selects [new ARMv7 edits for 1.7.6](patches/jarlpenguin/camera-save/camera-save.S), including when the translator runs the game. The builder consumes the [generated table](patches/jarlpenguin/camera-save/armv7.txt). With the NDK installed, test discovery [checks the table against the assembly](patches/jarlpenguin/camera-save/README.md#maintaining-the-patch). `split` and `candidate` default to stock. Use `--disable camera-save` for rollback. For both camera repairs together:

```sh
python build_split.py --apk The_Blockheads-1.7.6.apk --out camera.apk --provider camera-permission=jarlpenguin --provider camera-save=jarlpenguin
```

If PNG conversion returns no data, the filename is missing or the write fails, the camera shows the game's **Failed To Save Data** message with the attempted path and the camera's **OK** button. If the game cannot create a filename, it skips the write and shows `File: unavailable`. Dismissing the alert leaves the game running. A successful write keeps the original confirmation even if gallery indexing is delayed. Both paths still dismiss the camera, resume play and run the shutter, flash and achievement code. The Pictures destination, filename scheme, media scan and world export are unchanged.

For an optional host replay, install `unicorn` 2.x and set `CAMERA_GAME_APK` to the path of your original APK before running Python test discovery. It runs the original and patched ARM instructions with simulated platform calls. On Android, verify a real file and gallery entry, a failed save, dismissal and continued gameplay before enabling by default.

### Server welcome messages

`--provider welcome=jarlpenguin` selects [JarlPenguin's native and WebView changes](patches/jarlpenguin/welcome/) together. `split` and `candidate` default to Moyai's implementation. Use `--disable welcome` for stock. `webview-insets` and `webview-rescue` remain independent.

During welcome page composition, `libwelcomefix.so` suppresses the game's newline conversion and printable-ASCII filter. The editor receives the raw message, including literal `&#65;` and `<br/>`. Done sends the editor text to the existing JNI method before rebuilding the preview. This selection omits Moyai's entity encoder and the calls to `Screen.typed` and `Screen.shown`.

Both the initial page and the preview convert newlines to `<br/>` only when the message contains no `<`. Even `5 < 10` disables conversion, so line breaks can collapse in the WebView. HTML entities can render as characters while remaining literal in the editor. Test two saves and reopens on a disposable server, including blank lines and emoji, before changing defaults. Compare the editor, stored value and displayed page separately.

### WebView orientation

`--provider webview-orientation=jarlpenguin` applies [one checked manifest edit](patches/jarlpenguin/webview-orientation/) to `BlockheadsWebView` (used for both Instructions and server welcome) in `split` or `candidate`. Both default to `stock`, equivalent to `--disable webview-orientation`. There is no `webview-orientation=moyai` implementation.

It adds `android:screenOrientation="behind"` to request the orientation of the activity underneath and adds `screenSize` to `android:configChanges`. No renderer port or native/JNI change is included; Moyai's `webview-rescue`, `webview-insets`, `more-games`, `display` and `welcome` stay unchanged. See the [source record](patches/integration/README.md).

### WebView insets

On Android 11 and later, Moyai measures the game window when opening Instructions or the server welcome page. It adjusts button margins, adds top padding to the initial HTML and reacts to the keyboard. The editor can still extend under a side cutout, and the preview after DONE loses the initial HTML padding.

`--provider webview-insets=jarlpenguin` uses the [page's own window](patches/jarlpenguin/webview-insets/PageInsets.java) on Android 11+ and keeps stock layout on older releases. It pads only the bottom for the live keyboard and leaves the HTML, content width and cutout areas untouched, including after DONE, so text can scroll behind a camera. Only top-corner buttons overlapping a cutout shift inward toward the center; on a narrow window where the two sides would collide or clip, the whole button row moves down below the cutout so the editor still starts beneath every button.

These choices are independent. Omit a switch to restore its preset default. `--disable` selects stock.

| Switch | `split` / `candidate` default | Opt-in / rollback |
|---|---|---|
| `webview-insets` | `moyai` | `--provider webview-insets=jarlpenguin` or `--disable webview-insets` |
| `webview-orientation` | `stock` | `--provider webview-orientation=jarlpenguin` or `--disable webview-orientation` |
| `webview-rescue` | `moyai` | `--disable webview-rescue` |
| `welcome` | `moyai` | `--provider welcome=jarlpenguin` or `--disable welcome` |

Set `WEBVIEW_TEST_CLASSPATH` to a JUnit 4 / Robolectric API 35 classpath (as for `CAMERA_TEST_CLASSPATH`) to include `PageInsetsTest` in test discovery. On Android, rotate both ways, resize the window, show and hide the keyboard, and check the preview after DONE. Repeat with stock layout on an older release.

### Join links

`split` and `candidate` default to `join-link=moyai`. Moyai keeps the first invitation until the main menu is ready and no world is open. Later links go through the game's normal handler and can wait for another activation. Use `--disable join-link` for stock behavior.

`--provider join-link=jarlpenguin` selects [JarlPenguin's join fix](patches/jarlpenguin/join-link/). It registers `blockheads:` and limits HTTP and HTTPS to `theblockheads.net` paths beginning with `/join.php`. This includes longer paths such as `/join.php/extra`. Android may still open web links in a browser.

The latest pending invitation replaces earlier ones. At startup, it waits for the main menu so saved worlds can load first. If the next rendered frame finds a world open or loading, the invitation is discarded. Tap it again from the menu to join. If the world closes before another frame runs, the game can still open the invitation at the menu.

This port preserves the game's startup callbacks. `Screen.fixes` loads the native library. Test ordinary starts, repeated links, Home and return, the selected server and saved worlds on Android before changing defaults.

### Test the Back replacement and rollback

Use the same folder for these three builds to exercise cache invalidation. Keep the output APKs separate. `--x86` includes ARMv7, ARM64 and x86-64; use the same flags for all three.

```sh
python build_split.py --apk The_Blockheads-1.7.6.apk --x86 --build build/back --disable back-button --out build/back-off.apk
python build_split.py --apk The_Blockheads-1.7.6.apk --x86 --build build/back --provider back-button=fixture --out build/back-test.apk
python build_split.py --apk The_Blockheads-1.7.6.apk --x86 --build build/back --profile split --out build/back-control.apk
python tests/check_fixture.py build/back-control.apk build/back-off.apk build/back-test.apk
```

The [fixture](tests/fixtures/back/) replaces the Back method in `VerdeActivity` while retaining the separately selected splash getters. The replacement calls a Java helper that checks a native flag before moving the task to the background. The helper logs a missing library (possible during early startup) or incomplete initialization. The flag requires the ARM constructor followed by `JNI_OnLoad`. The fixture is for local testing only; `candidate` rejects it.

The checker compares uncompressed entries and compression methods outside signatures. It checks the extra JNI declaration, ARM library, translator proxies and runtime exports. It cannot establish whether the OS actually loaded them. Verify signing and alignment separately.

## Adding a provider

1. Record the source, notices, changes and distribution status in the [module inventory](patches/integration/README.md). Put standalone ports under [patches/jarlpenguin/](patches/jarlpenguin/README.md) and adapters under `patches/integration/`. Keep both out of `patches/*.c` and `export/`.
2. Add one `Provider` in [patching/providers.py](patching/providers.py). Declare its C sources, **all project headers**, flags and link libraries, Java files, resource copies, checked edits and hook targets together. `requires` and `conflicts` use exact `feature=provider` pairs. `before` and `after` are library names without `lib` or `.so`. The five upstream positions remain usable as anchors even if a library is omitted. A dependency on a specific implementation also needs `requires`.
3. For each decoded change, supply exact before/after files against the 1.7.6 intermediate with the replaced upstream feature omitted. All [edits](patching/edits.py) see that same intermediate. Each anchor must occur once. Overlapping spans, duplicate methods or labels, malformed XML and resource overwrites fail. Register shared callback or method ownership in `hooks`; merge competing edits in one reviewed adapter. Apktool and D8 still need to validate the result.
4. Build one ARMv7 library per native provider. Declare `initialization` as `('constructor',)`, `('JNI_OnLoad',)` or both in execution order. Declare new native methods as `package/Class.method(parameters)return` in `jni`, using DEX descriptors. The builder scans both game and helper DEX files, rejects new duplicate classes, and checks new declarations against exported JNI symbols. New dynamic `RegisterNatives` bindings need separate support and review. Keep the single `Screen.fixes` loader; omit per-port loader hunks.
5. Test the full, stock and replacement selections, including reuse of one build directory. Check both ABI paths and the control rollback. Keep behavior changes separate from the first working port.

The reviewed shared native targets are `EvolutionViewController.drawFrame` (display then join-link), `LoadWorldUI.optionsButton:` (LAN then export), `LoadWorldUI.windowInfoChanged:` (compact menu, LAN, export), `GameView.didBecomeActive` (Moyai selection then JarlPenguin music) and `GameView.didEnterBackground` (Moyai LAN then JarlPenguin music). Each wrapper calls its predecessor. Installing the compact menu first covers LAN's direct relayout when opening Options. `audiofix` loads between the `lan` and `drawfix` positions, so it updates its background flag before calling the earlier wrappers.

`webview-insets=jarlpenguin` and `welcome=jarlpenguin` edit separate parts of `BlockheadsWebView.onCreate`. The patcher checks both edits against the same smali and rejects overlaps. Other duplicate hook claims and load cycles fail. Review registration-table parsing and the chain list on every upstream sync. The report reflects declared or recognized targets; verify actual method encodings, previous calls and field access separately for each port.

## Keeping the split in sync

- [Native](patching/native.py): each `.inc` contains the implementation and its `JNI_OnLoad` registration, separated by a marker. The composer keeps the original order and builds one `libfixes.so`. Standalone libraries still use the original C files.
- [Smali and resources](patching/smali.py): `OWNERS` lists each target's hunks in order. `manifest.patch` and `activity.patch` keep edits that share lines together. The composer selects their individual changes and recalculates the hunk offsets. Apply the composed patch, not the fragments sequentially.
- [Binary](patching/binary.py): each group contains the original library name, file offset, expected bytes and replacement. All selected edits are checked before any library is written. Review upstream `build.py` changes to this table separately when merging.
- [Build selection](patching/profile.py): the selected `game.patch`, `Screen.java` and, when needed, `fixes.c` are written to `<build>/selected/`. The loader keeps `display` before `fixes` and `lan` before `exportworld`. Each may wrap a method installed by the preceding library.

After an upstream merge, run verification first. Review any new or reordered functions, registrations, hunks and Java dependencies. Update the ownership mappings as needed. The following commands **overwrite the tracked fragments** using the original files, so review local edits first:

```sh
python -m patching.native
python -m patching.smali
```

Inspect the generated diff and rerun the offline checks and APK comparison. Keep downstream changes separate from regenerated upstream fragments.
