# Standalone patches

**New for 1.7.6:** [camera permission](camera-permission/),
[camera save feedback](camera-save/) and [WebView insets](webview-insets/) were
developed in this fork. All three use the `jarlpenguin` provider name. See the
[source notes](../integration/README.md#new-camera-repairs-for-176) and
[WebView insets notes](../integration/README.md#new-webview-insets-helper-for-176)
for their game-derived context and provenance.

## Ports from 1.7.5

The following independently testable implementations come from
[JarlPenguin/blockheads-android-patches](https://github.com/JarlPenguin/blockheads-android-patches).
The [display scale](display/), [email invitation fix](email/), [16 ms surface wait](gl-wait/), [join link fix](join-link/), [music recovery](music/),
[music looping](music-loop/), [paint mixer](paint/), [world selection fix](selection/), [sign editor](signs/),
[world-exit sound cleanup](sounds/), [launch artwork](splash/), [startup storage request](storage/),
[WebView orientation](webview-orientation/) and [welcome message fix](welcome/)
are source ports under [GPL-3.0-only](LICENSE).
See the [inventory](../integration/README.md) for changes and game-derived context.
The [join link fix](join-link/) omits the 1.7.5 `Lifecycle.smali` cold-start hunk
and uses `Screen.fixes` instead of the loader hunk.

**Licence exception:** [GL startup](startup-gl/) follows JarlPenguin's approach
after launch. The 100 ms launch retry comes from Moyai and retains its
[PolyForm Noncommercial 1.0.0 terms and Required Notice](../../LICENSE.md).

Use `<feature>/` for the feature's own sources, decoded edits and tests. Keep
Moyai headers, `moyai.Screen`, loader changes and other fork-specific adapters
in [the integration layer](../integration/README.md). Pass values or callbacks
into the standalone code where needed. Add `common/` only when independently
tested ports actually share a helper.

For each import, preserve the original notices and record the exact source
revision and paths, applicable terms, local changes, dependencies and review
status in the inventory. Check `jni/Android.mk` and `jni/Application.mk`
before selecting compiler and linker options. Build from source. Carry over
the original behavior first; record later improvements separately.
