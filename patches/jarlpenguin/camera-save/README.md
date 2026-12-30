# Camera save feedback (Android 1.7.6)

This is new work for the fork. Select it with `--provider camera-save=jarlpenguin`.
The [permission repair](../camera-permission/) is independent. See the
[source notes](../../integration/README.md#new-camera-repairs-for-176) for provenance.

## Maintaining the patch

Edit [camera-save.S](camera-save.S). The builder reads the generated
[armv7.txt](armv7.txt) and checks each original word before applying the edits.
The same ARM instructions run on ARMv7 and through the translator. No extra
library or assembly step is needed during APK builds.

From the repository root, use the NDK from `fetch_deps.py` (r27c), or set
`ANDROID_NDK_HOME` to an NDK directory. The first command checks the table
and prints a diff on mismatch. The second **overwrites** it after an edit.

```sh
python patches/jarlpenguin/camera-save/generate.py
python patches/jarlpenguin/camera-save/generate.py --write
python -m unittest discover -s tests -p "test_camera_save.py" -v
```

[generate.py](generate.py) assembles in ARM state and links at zero to resolve
branches at the original addresses. In this library the patched code addresses
equal the file offsets. `ORIGINAL` lists the original words in ten ranges.
The generator treats zeros as `.org` padding, rejects empty instruction slots
and checks that no code appears between or beyond those ranges. Only the 54
replacement words and their guards go into the table.

The tests pin the ordered offset/original/replacement triples from the initial
binary patch. For an intentional instruction change, review the generated diff
and rerun the [ARM replay](../../../tests/camera/replay.py) before updating the
digest in [test_camera_save.py](../../../tests/test_camera_save.py). Set
`CAMERA_GAME_APK` to the original APK and install `unicorn` 2.x to include
the replay in the test command. The assembly check itself needs no game files.

## Control flow and register assumptions

These addresses are for the pinned **1.7.6** ARMv7 `libApplication.so`. The
1.7.5 IDA database has different offsets.

| Function | Entry | Relevant behavior |
|---|---:|---|
| `UIImageWriteToSavedPhotosAlbum` | `0x256560` | A C function called directly at `0x5c35c8`. The scanner's completion machinery is created only after a successful write. |
| `-[World doCameraScreenshot]` | `0x5c3278` | Reads the write result and filename immediately after the call. |
| `-[World sharePhotoFinished]` | `0x5c40b4` | Dismisses the camera and resumes play on either outcome. |
| `-[GameView presentSavedToCameraRollAlert]` | `0x93c874` | Presents the usual confirmation or the formatted error with OK. |

The album function normally returns `void`. Its one identified direct caller
uses a private convention: `r0` is 0 or 1 and `r2` is the autoreleased filename
or nil. The caller moves these into callee-saved `r4` and `r7` before calling
`sharePhotoFinished`. The path is used synchronously. Success means the PNG
write succeeded; gallery indexing can finish later.

Success uses the original Objective-C selector. Failure calls the same alert
implementation directly with a null `_cmd` in `r1` and the path in `r3`. This
reuses the strings from `-[GameView mainThreadFileWriteFailed:]` (`0x92059c`)
without registering its fatal alert. The camera keeps its delegate and OK
button. The existing code resumes at `0x5c3680` for sound, flash and cleanup.
