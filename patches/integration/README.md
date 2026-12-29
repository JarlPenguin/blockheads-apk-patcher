# Integration boundaries and module inventory

Keep adapters that depend on Moyai-specific APIs here. An adapter may use both
authors' interfaces. For instance, an adapter can pass measured insets to a
standalone display function. Keep the independent function testable without
`moyai.Screen` or `patches/objc.h`. The [provider registry](../../patching/providers.py)
owns build selection. No adapter or 1.7.5 port is enabled in this revision.

## Source records

Required Notice: Copyright 2026 daniiii5 (https://github.com/daniiii5/blockheads-apk-patcher)

| Module | Source and changes | Dependencies and terms |
|---|---|---|
| Moyai controls | [daniiii5/blockheads-apk-patcher at e7ec883d9339c4e151f5e89a59e306b6feea324f](https://github.com/daniiii5/blockheads-apk-patcher/tree/e7ec883d9339c4e151f5e89a59e306b6feea324f): `build.py`, `patches/`, `export/`, `guest/`, `runtime/`. Original sources retained. | [PolyForm Noncommercial 1.0.0 and Required Notice](../../LICENSE.md). See [credits](../../README.md#licence-and-credits) for game excerpts and separately licensed build dependencies. |
| Fork composition | [JarlPenguin fork at b5b6215b7db86fc9418dbef26872d2846a0d94b2](https://github.com/JarlPenguin/blockheads-apk-patcher/tree/b5b6215b7db86fc9418dbef26872d2846a0d94b2): `build_split.py` adapts `build.py`; `patching/` composes `patches/upstream/` from `fixes.c` and `game.patch` and groups binary edits from `build.py`. This change adds selection, validation and helper DEX scanning. | Depends on the controls above. Preserve the upstream terms and notice for derived material. New local work is LLM-assisted; no additional licence grant is asserted here. |
| `back-button=fixture` | New local integration test in `tests/fixtures/back/` and `tests/check_fixture.py`, based on the Back behavior and activity context in `patches/game.patch` at the Moyai revision above. `before.txt` and `after.txt` contain the 1.7.6 splash method signature. The new probe and Java helper have no 1.7.5 inputs. | Requires the shared loader, Android SDK/NDK and translator. The test uses game-derived context; game rights remain with their owners. Local test only. |
| JarlPenguin reference | [JarlPenguin/blockheads-android-patches at df26de96f19bb4cde4cf83e6aff86761b0be50e8](https://github.com/JarlPenguin/blockheads-android-patches/tree/df26de96f19bb4cde4cf83e6aff86761b0be50e8): individual diffs and `<feature>/jni/` sources and makefiles. No code, objects or artwork imported. | [GPL-3.0-only](https://github.com/JarlPenguin/blockheads-android-patches/blob/df26de96f19bb4cde4cf83e6aff86761b0be50e8/LICENSE). Check contributions, notices and asset provenance per port. Combined distribution remains unreviewed. |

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
