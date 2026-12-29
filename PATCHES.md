# Selecting and verifying patches

The baseline is Moyai's 1.7.6 patcher at `e7ec883`. The default `split` profile enables every upstream change. It still requires the exact 1.7.6 APK specified in the [build instructions](README.md#build-it). The fragments under `patches/upstream/` come from this project's `patches/game.patch` and `patches/fixes.c`. The [upstream licence and required notice](LICENSE.md) apply.

## Offline checks

Run from the repository root with Python 3.10+ and Git. These commands need no APK, Android SDK, JDK or Python dependencies.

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
| `back-button`, `loader-exit` | Move the task to the background on Back; terminate on the loader's failure path |
| `pause`, `gl-wait`, `startup-gl` | Remove the pause interrupt and splash exit; bound the surface wait; retry context creation and pump messages |
| `run-loop`, `audio-wait`, `paused-audio` | Guard run-loop work, skip the audio-service wait, reduce paused OpenAL polling |
| `webview-insets`, `webview-rescue` | Welcome page cutout and keyboard layout; handle renderer loss |
| `export` | Export button, activity, launcher shortcut, strings and database reader |
| `lan`, `drawfix` | LAN hooks and Java NSD helper; emulator vertex-array workaround |
| `join-link`, `welcome` | Each controls both its native hooks and its manifest or WebView changes |
| `music`, `sounds`, `privacy`, `selection`, `email`, `paint`, `signs`, `more-games` | Remaining individual hooks in `libfixes.so`; disabling `more-games` restores the original button |
| `fonts`, `server-directory`, `world-credit`, `tls` | Font handling, directory redirect and search, credit prompts, TLS 1.2 |

The ABI declarations, `Screen.start` and `Screen.fixes` stay in place. LAN uses the activity reference from `Screen.start` even when `display` is off. The welcome page's own cutout handling belongs to `webview-insets`. Disabling all features still leaves the translation infrastructure.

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
