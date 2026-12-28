"""Downloads into deps/ everything build.py needs besides Python, a JDK and your copy of the game.

  python fetch_deps.py

Every file is checked against the hash written here. About 1.5 GB of downloads, 7 GB on disk.
"""
import hashlib, os, shutil, struct, subprocess, sys, urllib.request, zipfile
from pathlib import Path

DEPS = Path(__file__).resolve().parent / 'deps'
GOOGLE = 'https://dl.google.com/android/repository/'
HOST = {'win32': 'windows', 'linux': 'linux', 'darwin': 'macosx'}[sys.platform]

# folder in deps/: address, sha256, folder inside the zip
ZIPS = {
    'ndk': {'windows': (GOOGLE + 'android-ndk-r27c-windows.zip', '27e49f11e0cee5800983d8af8f4acd5bf09987aa6f790d4439dda9f3643d2494', 'android-ndk-r27c'),
            'linux': (GOOGLE + 'android-ndk-r27c-linux.zip', '59c2f6dc96743b5daf5d1626684640b20a6bd2b1d85b13156b90333741bad5cc', 'android-ndk-r27c')},
    'build-tools': {'windows': (GOOGLE + 'build-tools_r36_windows.zip', 'aa1095cb14d83e483818a748a2c06faaeb8e601561b06a356a119a1b2ca280d3', 'android-16'),
                    'linux': (GOOGLE + 'build-tools_r36_linux.zip', '5d9ac77fb6ff43d9da518a337b4fcf8f9097113df531d99ccefe80ef7ce8250b', 'android-16')},
    'platform': {None: (GOOGLE + 'platform-36_r02.zip', '37607369a28c5b640b3a7998868d45898ebcb777565a0e85f9acf36f29631d2e', 'android-36')},
}
APKTOOL = ('https://github.com/iBotPeaches/Apktool/releases/download/v3.0.3/apktool_3.0.3.jar', 'dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423')
# Android 7.0's own C library and linker, which the 32-bit code runs against inside the translator
ANDROID7 = (GOOGLE + 'sys-img/android/armeabi-v7a-24_r07.zip', '42690977fe4b97b0643da11a2b42742b2e3d5b8849dcdd6893e0b92d6618c91d')
SYSTEM = {'bin/linker': 'b9c6e172a16c5e1337cca905bc3457392e877ffc3b040e250929a5ca56afdaaa',
          'lib/libc.so': '076861a228fd9c7a41c164d625b6141fd1e0c6d74b814b484e136dc3b64c2232',
          'lib/libm.so': '0b8893c6470034862bc571bf940bb65b7c31cedddfe91ea6578dc7a50efeb4e8',
          'lib/libdl.so': '0ede9f6cf5fbee3fe31d093b13613db9561c382d5e7ad64e79f43b5f6541e8ff',
          'lib/libstdc++.so': 'c323c21d79ad7ff798da99c7446f3fd3e742458652141f5eedf10eea75c8dec6'}
REPOS = {'dynarmic': ('https://github.com/Vita3K/dynarmic', 'e6fc9c5d8e6bad0572fd916a734d144d5048258c'),
         'boost': ('https://github.com/Vita3K/ext-boost', 'ff5f55bd97a93b23d6e5cb6d192290fb49b3f002')}


def download(url, sha, to):
    if not to.exists():
        print('downloading', url, flush=True)
        part = to.with_name(to.name + '.part')
        with urllib.request.urlopen(url) as r, open(part, 'wb') as f:
            shutil.copyfileobj(r, f, 1 << 20)
        part.replace(to)
    with open(to, 'rb') as f:
        got = hashlib.file_digest(f, 'sha256').hexdigest()
    if got != sha:
        sys.exit(f'{to}: sha256 is {got}, expected {sha}. Delete it to download it again.')
    return to


def unzip(z, to, inside):
    tmp = to.with_name(to.name + '.tmp')
    shutil.rmtree(tmp, ignore_errors=True)
    if os.name == 'nt':
        with zipfile.ZipFile(z) as f:
            f.extractall('\\\\?\\' + str(tmp))
    else:  # zipfile loses the executable bits and the symbolic links
        subprocess.run(['unzip', '-q', z, '-d', tmp], check=True)
    (tmp / inside).rename(to)
    shutil.rmtree(tmp, ignore_errors=True)


def ext4_files(img, paths):
    """Reads files out of a plain ext4 image: enough of the format for Android's system.img."""
    img.seek(1024); sb = img.read(1024)
    size = 1024 << struct.unpack_from('<I', sb, 24)[0]
    per_group, isize = struct.unpack_from('<I', sb, 40)[0], struct.unpack_from('<H', sb, 88)[0]
    desc = struct.unpack_from('<H', sb, 254)[0] if struct.unpack_from('<I', sb, 96)[0] & 0x80 else 32

    def at(off, n):
        img.seek(off); return img.read(n)

    def data(ino):
        g, i = divmod(ino - 1, per_group)
        table = struct.unpack_from('<I', at((size if size > 1024 else 2048) + g * desc, desc), 8)[0]
        node = at(table * size + i * isize, isize)
        length = struct.unpack_from('<I', node, 4)[0]
        assert struct.unpack_from('<I', node, 32)[0] & 0x80000, 'only files kept as extents'
        out = bytearray(length)

        def extents(b):
            magic, n, _, depth = struct.unpack_from('<4H', b)
            assert magic == 0xF30A
            for k in range(1, n + 1):
                if depth:
                    extents(at(struct.unpack_from('<I', b, 12 * k + 4)[0] * size, size))
                else:
                    first, count, _, start = struct.unpack_from('<IHHI', b, 12 * k)
                    d = at(start * size, count * size)[:max(0, length - first * size)]
                    out[first * size:first * size + len(d)] = d
        extents(node[40:100])
        return bytes(out)

    def find(folder, name):
        b, o = data(folder), 0
        while o < len(b):
            ino, rec, n = struct.unpack_from('<IHB', b, o)
            if ino and b[o + 8:o + 8 + n] == name.encode():
                return ino
            o += rec
        raise FileNotFoundError(name)

    for p in paths:
        ino = 2
        for part in p.split('/'):
            ino = find(ino, part)
        yield p, data(ino)


def main():
    cache = DEPS / 'downloads'
    cache.mkdir(parents=True, exist_ok=True)
    for name, by_host in ZIPS.items():
        if (DEPS / name).exists():
            continue
        url, sha, inside = by_host.get(HOST) or by_host.get(None) or sys.exit(f'{name}: no download known for {HOST}')
        unzip(download(url, sha, cache / url.split('/')[-1]), DEPS / name, inside)
    download(*APKTOOL, DEPS / 'apktool.jar')
    for name, (url, commit) in REPOS.items():
        d = DEPS / name
        if not (d / '.git/done').exists():
            print('cloning', url, flush=True)
            for a in (['init', '-q', str(d)], ['-C', str(d), '-c', 'core.autocrlf=false', 'fetch', '-q', '--depth', '1', url, commit],
                      ['-C', str(d), '-c', 'core.autocrlf=false', '-c', 'core.longpaths=true', 'checkout', '-q', '-f', commit]):
                subprocess.run(['git', *a], check=True)
            (d / '.git/done').touch()
    sys_ = DEPS / 'sys'
    if not all((sys_ / p.split('/')[-1]).exists() for p in SYSTEM):
        sys_.mkdir(exist_ok=True)
        with zipfile.ZipFile(download(*ANDROID7, cache / ANDROID7[0].split('/')[-1])) as z:
            z.extract('armeabi-v7a/system.img', cache)
        img = cache / 'armeabi-v7a/system.img'
        with open(img, 'rb') as f:
            for p, d in ext4_files(f, SYSTEM):
                got = hashlib.sha256(d).hexdigest()
                if got != SYSTEM[p]:
                    sys.exit(f'{p}: sha256 is {got}, expected {SYSTEM[p]}')
                (sys_ / p.split('/')[-1]).write_bytes(d)
        img.unlink()
    print('deps/ is ready')


if __name__ == '__main__':
    main()
