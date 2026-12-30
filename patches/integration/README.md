# Integration boundaries and module inventory

Keep adapters that depend on Moyai-specific APIs here. An adapter may use both
authors' interfaces. For instance, an adapter can pass measured insets to a
standalone display function. Keep the independent function testable without
`moyai.Screen` or `patches/objc.h`. The [provider registry](../../patching/providers.py)
owns build selection. The email, world selection, sign, sound, storage and welcome ports are opt-in.

## Source records

Required Notice: Copyright 2026 daniiii5 (https://github.com/daniiii5/blockheads-apk-patcher)

| Module | Source and changes | Dependencies and terms |
|---|---|---|
| Moyai controls | [daniiii5/blockheads-apk-patcher at e7ec883d9339c4e151f5e89a59e306b6feea324f](https://github.com/daniiii5/blockheads-apk-patcher/tree/e7ec883d9339c4e151f5e89a59e306b6feea324f): `build.py`, `patches/`, `export/`, `guest/`, `runtime/`. Original sources retained. | [PolyForm Noncommercial 1.0.0 and Required Notice](../../LICENSE.md). See [credits](../../README.md#licence-and-credits) for game excerpts and separately licensed build dependencies. |
| Fork composition | [JarlPenguin fork at b5b6215b7db86fc9418dbef26872d2846a0d94b2](https://github.com/JarlPenguin/blockheads-apk-patcher/tree/b5b6215b7db86fc9418dbef26872d2846a0d94b2): `build_split.py` adapts `build.py`; `patching/` composes `patches/upstream/` from `fixes.c` and `game.patch` and groups binary edits from `build.py`. This change adds selection, validation and helper DEX scanning. | Depends on the controls above. Preserve the upstream terms and notice for derived material. New local work is LLM-assisted; no additional licence grant is asserted here. |
| `back-button=fixture` | New local integration test in `tests/fixtures/back/` and `tests/check_fixture.py`, based on the Back behavior and activity context in `patches/game.patch` at the Moyai revision above. `before.txt` and `after.txt` contain the 1.7.6 splash method signature. The new probe and Java helper have no 1.7.5 inputs. | Requires the shared loader, Android SDK/NDK and translator. The test uses game-derived context; game rights remain with their owners. Local test only. |
| `email=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [Original `mail-invite-fix/jni/` at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8/mail-invite-fix/jni): [mailinvitefix.c](../jarlpenguin/email/mailinvitefix.c) unchanged, build flags from `Android.mk` and `Application.mk`. The registry supplies the shared loader in place of `mail-invite-fix.patch`. | [GPL-3.0-only](../jarlpenguin/LICENSE). Requires the game's Objective-C runtime, ARMv7 API 21, log and dl. Constructor only; no new JNI declarations. Combined distribution remains unreviewed. |
| `selection=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [Original `world-selection-fix/jni/` at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8/world-selection-fix/jni): [worldselectionfix.c](../jarlpenguin/selection/worldselectionfix.c) unchanged. Retained the ARMv7 API 21 target and `-llog` from `Application.mk` and `Android.mk`; added `-Wall` and explicit `-ldl`. The shared loader replaces `world-selection-fix.patch`. | [GPL-3.0-only](../jarlpenguin/LICENSE). Requires the game's Objective-C runtime and `MainMenuUI.currentWorldIndex` symbol. Constructor only; no new JNI declarations. Combined distribution remains unreviewed. |
| `signs=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [JarlPenguin/blockheads-android-patches at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8): `sign-fix/jni/signfix.c`, build flags from `Android.mk` and `Application.mk`, `sign-fix.patch` TextView hunks, `LICENSE`. [Port](../jarlpenguin/signs/) adapted 2026-12-29: corrected display and callback return types, converted hunks to checked edits, caught a missing JNI library, omitted the loader hunk. | [GPL-3.0-only](../jarlpenguin/LICENSE). TextView context is game-derived. Requires the game's Objective-C runtime, ARMv7 API 21, log and dl. The registry supplies the shared loader and translator. Combined distribution remains unreviewed. |
| `sounds=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [Original `sfx-exit-fix/jni/` at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8/sfx-exit-fix/jni): [sfxexitfix.c](../jarlpenguin/sounds/sfxexitfix.c) unchanged, build flags from `Android.mk` and `Application.mk`. The registry uses the shared loader in place of the original `sfx-exit-fix.patch` loader hunk. | [GPL-3.0-only](../jarlpenguin/LICENSE). Requires the game's Objective-C runtime, ARMv7 API 21, log and dl. Constructor only; no new JNI declarations. Combined distribution remains unreviewed. |
| `storage=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [Original `permissions-fix.patch` at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/blob/df26de96f19bb4cde4cf83e6aff86761b0be50e8/permissions-fix.patch). [Port](../jarlpenguin/storage/) adapted 2026-12-30: six checked edits replace the 1.7.6 expansion/version gate, keep `checkLicense` with `startGame` in `onCreate`, remove both calls from the results, and guard the post-splash request by API, game focus and activity state. | [GPL-3.0-only](../jarlpenguin/LICENSE). Game-derived `Lifecycle$1` and `VerdeActivity` context. Requires the existing support-v4 classes, `Lifecycle.access$000()` focus accessor and manifest storage declaration. No native library or JNI changes. Combined distribution remains unreviewed. |
| `welcome=jarlpenguin` | Copyright (C) 2026 JarlPenguin and contributors. [JarlPenguin/blockheads-android-patches at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8): `welcome-fix/jni/welcomefix.c` unchanged; flags from `Android.mk` and `Application.mk`. [Port](../jarlpenguin/welcome/): converted the four `welcome-fix.patch` WebView hunks to checked edits and replaced its loader hunk with the shared loader. | [GPL-3.0-only](../jarlpenguin/LICENSE). WebView context is game-derived. Requires the game's Objective-C runtime, ARMv7 API 21, log and dl. Constructor only; no new JNI declarations. Combined distribution remains unreviewed. |

On 2026-12-29, a local, LLM-assisted change to `signs=jarlpenguin` added
bounded prefix search in `signfix.c` and `paste.h` using Foundation's
composed-character ranges. The sign port's licence and dependencies apply.

## New camera repairs for 1.7.6

- `camera-permission=jarlpenguin`: [Java Fragment and two checked edits](../jarlpenguin/camera-permission/), new LLM-assisted work for this fork. The edit context comes from the pinned 1.7.6 `com.noodlecake.utils.NoodlePermissionGranter` in `classes3.dex`. Uses the Android platform Fragment API on API 23+ and the existing `nativePermissionGrantedResult(IZ)V` bridge. No 1.7.5 sources, new native code or Moyai-specific Java APIs. Game rights remain with their owners. No additional licence grant or distribution approval is asserted.

- `camera-save=jarlpenguin`: [assembly](../jarlpenguin/camera-save/camera-save.S), [generator](../jarlpenguin/camera-save/generate.py), [checked instruction table](../jarlpenguin/camera-save/armv7.txt) and [ARM replay](../../tests/camera/replay.py), new LLM-assisted work for this fork. Original instruction context and offsets come from the pinned 1.7.6 ARMv7 `libApplication.so` (`733d821027d69de329d0ba171df2e6013d612edf5a4d327badd001acc30b94c7`). Uses the album routine, camera alert, and title and format string from `GameView.mainThreadFileWriteFailed:`. No 1.7.5 source, new library or JNI dependency. The builder applies the table separately from the upstream binary groups. Game rights remain with their owners; no additional licence grant or distribution approval is asserted.

## Before distribution

Record each module's author and notices, exact repository revision and original
paths, terms, modifications, dependencies, and distribution status. Record any
additional written permission and its scope. Git authorship alone cannot settle
third-party or game rights. The maintainer claims rights in LLM-assisted work
only to the extent available.

The original project's [CLA](https://github.com/JarlPenguin/blockheads-android-patches/blob/df26de96f19bb4cde4cf83e6aff86761b0be50e8/CLA.md)
limits its separate prebuilt permission to authorized recipients and builds,
requires independent permission for the base game, and requires public
GPL-3.0-only corresponding source for all repository modifications in that
build. Do not assume that permission covers a combined fork. Separate files,
imports and commits do not establish permission to redistribute a combination.
Keep uncertain components out of published artifacts pending review by the
rights holders. This inventory changes no licences or contributor agreements.
