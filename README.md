# The Blockheads 1.7.6 for today's Android phones

A patcher for **your own copy** of The Blockheads 1.7.6 for Android. It produces an APK that also installs on phones that only run 64-bit apps (the Pixel 7 and later, for example), fills the whole screen, runs at up to 120 frames per second, fixes old bugs, drops the adverts and trackers, brings back local network games, and lets you export your worlds.

Most of the code and text here was written with an AI assistant (Claude). A person decides what goes in.

<a href="https://madebyhuman.iamjarl.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://madebyhuman.iamjarl.com/badges/loop-black.svg"><img src="https://madebyhuman.iamjarl.com/badges/loop-white.svg" alt="Human in the Loop" width="180"></picture></a>

> [!IMPORTANT]
> This is an unofficial fan project, not an official port. David Frampton (majicDave), the creator of The Blockheads, knows about it and has no problem with it. Noodlecake and Apportable, who worked on the Android version, are not involved.
>
> If you share it, please respect Dave's wishes: don't charge for it, don't put it on the Play Store and don't present it as official.
>
> The game is not in this repository: to build the patched APK, you need your own APK of version 1.7.6.

The code can be read and changed, but not sold or used commercially: see [the licence](#licence-and-credits).

## Get it

- **Ready to install:** the APKs are shared on the [Project Moyai Discord](https://discord.gg/YRc97rDMFa), not here.
- **Build it yourself:** follow [Build it](#build-it). You can also use your own build to [check the APK from Discord](#check-an-apk-somebody-gives-you).

> [!WARNING]
> The patched APK has a different signature from the original, so Android won't install it over the game from the store. **Uninstalling the original deletes the worlds saved on that phone.**

## What it does

The game was only ever released as 32-bit ARM code, and its source is not public, so it can't be compiled again for 64-bit phones. The patched APK keeps the original code and adds a translator next to it.

| Your phone | What runs |
|---|---|
| Runs 32-bit apps | The game's own code, directly |
| Runs only 64-bit apps | The same code, translated to 64-bit while it runs |

No other app is needed, and nothing is downloaded when it starts.

### Up to 120 frames per second

The game drew 30 frames a second. Now it follows the screen, up to 120, if the phone keeps up. What you do online goes out with the next frame instead of waiting for a timer. Game speed, saving, and how often moving things are sent stay as they were.

### No adverts or trackers

The game's advert and analytics services no longer start, so it doesn't ask for consent either. Their code is still inside the APK, unused.

### Export a world

In the main menu, open a single-player world's **OPTIONS...** and tap **EXPORT WORLD**, then choose where to save the `.zip`. On Android 7.1 or later you can also press and hold the game's icon and choose **Export world**. It uses Android's own file picker, so it needs no storage permission, and nothing is sent anywhere.

The `.zip` holds the world's folder as the game keeps it (`<id>/world_db/data.mdb` and the map pictures). From the icon while you are playing, you get the world as it was last saved. There is no import.

### Play on the local network

Both phones must be on the same Wi-Fi. One opens the world's **OPTIONS...** and taps **HOST LAN GAME...**; the other goes to **JOIN WORLD** and looks in **LOCAL NETWORK...**.

## Build it

Use `build_split.py` to build this fork. It enables all upstream 1.7.6 patches by default. We keep Moyai's original `build.py` unchanged to make it easier to merge upstream updates.

See [Selecting and verifying patches](PATCHES.md) for individual switches, the upstream comparison build and the offline tests.

You need Windows or Linux on x86-64 (so far only tried on Windows), Python 3.10 or later, git, a JDK (17 or later) and about 10 GB of disk.

```sh
pip install -r requirements.txt
python fetch_deps.py
python build_split.py --apk The_Blockheads-1.7.6.apk --out TheBlockheads-patched.apk
```

`fetch_deps.py` downloads the tools from Google and GitHub and checks each one against a hash or commit written in the script. `build_split.py` only accepts this APK:

```
The_Blockheads-1.7.6.apk   99,722,349 bytes
sha256 cae0371354dfda125793ba974c1f7a55b2161ed6d9c458f962da9eb468f8ec54
```

The first build creates `debug.keystore`, your signing key. Keep it: Android only installs an update over the app if both have the same signature. Never publish it. An APK you build won't install over one from Discord either, because the keys are different.

Options: `--prefer64` uses the translator also on phones that could run the 32-bit code. `--x86` adds x86_64, for the Android emulator: without it the emulator translates the translator, and the game goes black or closes. Give the emulator 8 GB of memory; with 4 Android closes the game.

## Check an APK somebody gives you

You don't have to trust anybody's APK. Build your own and compare what is inside:

```sh
python compare.py TheBlockheads-patched.apk theirs.apk
```

It compares every file except the signature, which is different for each person who builds. `SAME` means that the other APK is exactly what this code produces.

The build gives the same files every time: two builds in different folders on the same computer (Windows 11, JDK 25) were identical. Building on Linux, or with another JDK version, has not been compared.

## What each patch changes

Nothing here touches licence checks or the time crystal shop, and no time crystals are given away. One change removes the prompt to pay for server time, a service that has closed.

**New code**

| Path | What it is |
|---|---|
| `runtime/` | The 64-bit side: the translator ([dynarmic](https://github.com/Vita3K/dynarmic)), memory, system calls, Java and OpenGL |
| `guest/` | Small 32-bit programs that start the game inside the translator, and its self-test |
| `export/`, `patches/exportworld.c` | The world exporter and its button in the game |
| `patches/dynarmic.patch` | Less memory per block of translated code, and a fix for when its cache fills up on arm64 |

**`patches/*.c`: small libraries that fix the game's native code while it runs.** Each section starts with the bug it fixes. If a part doesn't find what it needs, it leaves the game as it was.

| File | What it does |
|---|---|
| `display.c`, `export/moyai/Screen.java` | Every phone was drawn as an old iPhone: wrong resolution, a black strip next to the camera, sideways if opened lying flat. Now the game fills the screen, follows the phone's rotation, and keeps its buttons clear of the camera |
| `frames.c`, `export/moyai/Screen.java` | The screen sets the pace instead of a timer at 30 a second. The network is read before each frame and sent right after it. While you choose a photo, the game keeps answering the server |
| `export/moyai/Stay.java` | Choosing a photo for a painting got you thrown out of online worlds: Android leaves an app nobody sees without network after five seconds. A notification keeps it connected meanwhile, for five minutes at most |
| `lan.c`, `export/moyai/Lan.java` | Hosting and joining on the local network. The buttons were missing, worlds were not found, and hosting stopped as soon as the welcome page opened |
| `fixes.c` | Music that did not come back after leaving the game; rain and wind that went on after leaving a world; join links lost if the game was closed, and broken in e-mails; signs that turned to capitals; letters and line breaks lost in welcome messages; black pictures in the paint mixer; "Privacy Setting Changed" after unrelated messages; menus that closed when you came back to the game. Paintings with a picture were compressed again, three times over, each time the chest or the pockets they were in changed: now once. It also stops the adverts and trackers, and removes the MORE GAMES button |
| `drawfix.c` | Crash when entering a world on the Android emulator, from a pointer to freed memory |
| `exportworld.c` | The export button |
| `objc.h` | What they share: finding and replacing the game's methods |

**`patches/game.patch`: the Java side and the manifest**

- Leaving the game and coming back, also while it loads, no longer freezes or breaks it.
- Less work, and less battery, while the game is in the background.
- The screens, services and receivers of the advert companies are gone from the manifest.
- Changing Android's display size, or the window's, no longer closes it.
- The server's welcome page fills the screen too.
- The exporter's screen, its entry in the icon's menu, and a round icon.

**A few bytes in the original libraries.** The table in [`patching/binary.py`](patching/binary.py) lists each one, with the old and the new bytes and the reason:

- Fonts: reads the font list of recent Android versions. Without this the game closed when entering a world.
- Audio: polls less often while paused.
- Settings: when they could not be read back after saving them, the game tried again without end, and could freeze. Now it tries once, and again the next time something is saved.
- HTTPS: uses TLS 1.2, since today's servers refuse 1.0.
- Server list: asks `theblockheads.me`, a community service, instead of `cloud.theblockheads.net`, which no longer exists. **That service sees your IP address and what you search for.**
- No "LOW WORLD CREDIT!" message: servers were paid by the day, and that service has closed.

## Tested

In December 2026 and January 2027, on the Android 17 emulator (x86_64, so through the translator):

| What | Result |
|---|---|
| Menu upright and in both sideways positions, with a camera cutout | Fills the screen, no button under the camera |
| Home and back: in the menu, in a world, with a message open, while loading | No freeze, same screen as before |
| Music after coming back to the game | Plays again |
| Screen off and on; changing the display size and the resolution with the game open | Right size at once |
| Local network: finding other worlds, hosting one, stopping when you leave | Works, with a simulated second device |
| Join links with the game closed and open; the text of the e-mail invitation | Works |
| Frames per second, with the screen at 120 Hz | At best 117 to 120 in the menu, 105 to 120 in a world and 90 to 120 online. Later the same day the same APK gave 57 to 70: it depends on how fast the computer, or the phone, is |
| Walking speed at 60 and at 120 | The same |
| Moving a painting in a chest that holds four large ones | 18 to 21 ms, 58 to 65 before |
| Choosing a photo online, 40 seconds in the gallery, and making the painting | Still connected; before, out after 8 to 14 seconds |
| A wall of 70 large paintings online | Loads in about 3 seconds |
| Signs, welcome message and its editor, privacy message, creating and leaving a world | Works |

An earlier version of this project passed longer tests: 20 times into a world and out, 12 minutes of random touches, and the game's own 32-bit code on Android 11. The files in `patches/` have been rewritten since, and **those tests have not been repeated**.

Not tested with this version: real phones, 32-bit phones, two real devices on the same network, the paint mixer, and rain when leaving a world.

## Known limits

- Mostly tested on emulators. Real phones are where problems are most likely to show up: please open an issue with the model and the Android version.
- One player reports that the game freezes after a while on a Galaxy S24 Plus. The retries when saving settings, now gone, could be the cause, but nobody has confirmed it.
- The game never checked the certificate of the servers it talks to over HTTPS, and it still doesn't.
- Play Games achievements don't work: Google only accepts the game signed by its publisher.
- As in the original, the settings are saved when you leave the game with Home, not if it is closed by force.
- Pressing Home between the end of loading and the main menu closes the game. The original does that on purpose.
- On the arm64 Android emulator the code is translated twice, and the emulator itself can close after a while.

## Development

`python tests/run.py` tests the exporter's reader, the welcome message's text and how compressed data is told apart (run `fetch_deps.py` first). The translator's self-test is `bhtest`, built next to the libraries in `build/arm64-v8a`: copy it to the device with `build/guest/libguesttest.so` and run `./bhtest <folder>`.

## Licence and credits

This project's own code is under the [PolyForm Noncommercial License 1.0.0](LICENSE.md), Copyright 2026 daniiii5. In short, and without replacing the text of the licence:

- You may use it, change it and share it, but not for commercial purposes.
- If you share it, changed or not, you must include the licence and the line `Required Notice: Copyright 2026 daniiii5 (https://github.com/daniiii5/blockheads-apk-patcher)`. You can't pass it off as yours.
- The source is available, but this is not an "open source" licence, because it forbids commercial use.

Credits:

- The Blockheads: Majic Jungle Software (David Frampton). Android version: Noodlecake Studios, with Apportable's runtime. All rights are theirs, including the short pieces of the game's code that `patches/game.patch` and `build.py` quote to know what to change. This licence doesn't cover them.
- [JarlPenguin](https://github.com/JarlPenguin/blockheads-android-patches) found and documented many of these bugs first, for version 1.7.5, and earlier versions of this project used those fixes. The ones here were written again for this project and their code is not included.
- [Blockheads-Club](https://github.com/Blockheads-Club/blockheads-patcher), [juanmuscaria](https://github.com/juanmuscaria/blockheads-patch) and [Harkavya](https://github.com/Harkavya/reviveheads) also describe bugs of the game in their projects, and pointed at some of those fixed here. None of their code is included.
- Downloaded when you build, not included: [dynarmic](https://github.com/Vita3K/dynarmic) (0BSD), with biscuit, fmt, mcl, oaknut, robin-map, Zycore and Zydis (MIT) and Xbyak (BSD 3-Clause); [Boost](https://www.boost.org) (BSL-1.0); Android's C library and linker (BSD and Apache 2.0); [Apktool](https://apktool.org) (Apache 2.0); the Android NDK and SDK tools, under Google's terms. `patches/dynarmic.patch` changes dynarmic and quotes parts of it.

If you own the rights to the game and want this taken down, open an issue and it will be.
