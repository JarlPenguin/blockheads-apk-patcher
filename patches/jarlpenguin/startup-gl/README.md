# GL startup (`startup-gl=jarlpenguin`)

After launch, this provider follows [JarlPenguin's 1.7.5 approach](https://github.com/JarlPenguin/blockheads-android-patches/blob/df26de96f19bb4cde4cf83e6aff86761b0be50e8/background-freeze-fix.patch).
It leaves the game's single `readySurface()` call per tick intact. Select
the wait duration separately with `gl-wait`.

At launch, `retry.before.txt` and `retry.after.txt` apply the unchanged
`GLSurfaceView$1` [100 ms retry](../../upstream/smali/startup-gl.patch) from
[Moyai's 1.7.6 patcher](https://github.com/daniiii5/blockheads-apk-patcher/tree/e7ec883d9339c4e151f5e89a59e306b6feea324f).
The surrounding smali comes from the game. Moyai's edit retains its
[PolyForm Noncommercial 1.0.0 terms](../../../LICENSE.md) as an exception
to the parent directory's GPL licence.

Required Notice: Copyright 2026 daniiii5 (https://github.com/daniiii5/blockheads-apk-patcher)
