"""Builds one APK of the game that runs on 32-bit and on 64-bit-only Android phones.

The game's ARM libraries stay as they are, for phones that can run them. Next to them
goes a 64-bit set with the same names, which runs those same libraries through runtime/.

  pip install -r requirements.txt
  python fetch_deps.py
  python build.py --apk The_Blockheads-1.7.6.apk --out TheBlockheads-armv7-arm64.apk

--apk is your own copy of the game. Needs git and a JDK (17 or newer): the one in JAVA_HOME or PATH, or --java.
"""
import argparse, hashlib, io, os, re, shutil, struct, subprocess, sys, zipfile
from pathlib import Path
from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
DEPS = HERE / 'deps'
NDK = DEPS / 'ndk'
EXE = '.exe' if os.name == 'nt' else ''
TRAP_GL = 0x11000
ORIGINAL = 'cae0371354dfda125793ba974c1f7a55b2161ed6d9c458f962da9eb468f8ec54'  # The Blockheads 1.7.6, 99,722,349 bytes


def run(*cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        sys.exit(f"{Path(str(cmd[0])).name} failed:\n{r.stdout[-6000:]}\n{r.stderr[-6000:]}")
    return r.stdout


# --- the dex: every native method the game's Java side declares

def uleb(b, o):
    v = s = 0
    while True:
        x = b[o]; o += 1
        v |= (x & 127) << s; s += 7
        if x < 128:
            return v, o


def natives(dex):
    h = struct.unpack_from('<20I', dex, 32)
    s_off, t_off, p_off, m_off, c_n, c_off = h[7], h[9], h[11], h[15], h[16], h[17]

    def string(i):
        o = struct.unpack_from('<I', dex, s_off + 4 * i)[0]
        _, o = uleb(dex, o)
        return dex[o:dex.index(0, o)].decode('utf-8', 'surrogatepass')

    def type_(i):
        return string(struct.unpack_from('<I', dex, t_off + 4 * i)[0])

    out = []
    for c in range(c_n):
        cls, *_, data, _ = struct.unpack_from('<8I', dex, c_off + 32 * c)
        if not data:
            continue
        n = []
        o = data
        for _ in range(4):
            v, o = uleb(dex, o); n.append(v)
        for _ in range((n[0] + n[1]) * 2):
            _, o = uleb(dex, o)
        for count in n[2:]:
            m = 0
            for _ in range(count):
                d, o = uleb(dex, o); m += d
                flags, o = uleb(dex, o)
                _, o = uleb(dex, o)
                if flags & 0x100:
                    _, proto, name = struct.unpack_from('<HHI', dex, m_off + 8 * m)
                    _, ret, params = struct.unpack_from('<III', dex, p_off + 12 * proto)
                    types = []
                    if params:
                        k = struct.unpack_from('<I', dex, params)[0]
                        types = [type_(i) for i in struct.unpack_from(f'<{k}H', dex, params + 4)]
                    out.append((type_(cls)[1:-1], string(name), types, type_(ret)))
    return out


def mangle(s):
    r = ''
    for ch in s:
        if ch in '/.': r += '_'
        elif ch == '_': r += '_1'
        elif ch == ';': r += '_2'
        elif ch == '[': r += '_3'
        elif ch.isascii() and ch.isalnum(): r += ch
        else: r += '_0%04x' % ord(ch)
    return r


C_TYPE = {'Z': 'jboolean', 'B': 'jbyte', 'C': 'jchar', 'S': 'jshort', 'I': 'jint', 'J': 'jlong', 'F': 'jfloat', 'D': 'jdouble', 'V': 'void'}
FIELD = {'Z': 'z', 'B': 'b', 'C': 'c', 'S': 's', 'I': 'i', 'J': 'j', 'F': 'f', 'D': 'd'}


def write_natives(found, gen):
    head = ['#pragma once', 'struct Native { const char *cls, *name, *sig, *params; char ret; const char *symbol, *long_symbol; };']
    code = ['#include <jni.h>', '#include "natives.h"', 'jvalue native_call(int id, JNIEnv* e, jobject self, const jvalue* a);', 'const Native g_natives[] = {']
    body = []
    overloaded = {}
    for c, n, *_ in found:
        overloaded[c, n] = overloaded.get((c, n), 0) + 1
    for i, (c, n, types, ret) in enumerate(found):
        short = f'Java_{mangle(c)}_{mangle(n)}'
        long = short + '__' + mangle(''.join(types))
        kinds = ''.join('L' if t[0] in 'L[' else t for t in types)
        rk = 'L' if ret[0] in 'L[' else ret
        code.append(f'    {{"{c.replace("/", ".")}", "{n}", "({"".join(types)}){ret}", "{kinds}", \'{rk}\', "{short}", "{long}"}},')
        args = ''.join(f', {C_TYPE.get(k, "jobject")} a{j}' for j, k in enumerate(kinds))
        fill = ''.join(f' a[{j}].{FIELD.get(k, "l")} = a{j};' for j, k in enumerate(kinds))
        call = f'native_call({i}, e, self, a)'
        call = f'{call};' if rk == 'V' else f'return {call}.{FIELD.get(rk, "l")};'
        body.append(f'extern "C" JNIEXPORT {C_TYPE.get(rk, "jobject")} {long if overloaded[c, n] > 1 else short}(JNIEnv* e, jobject self{args}) '
                    f'{{ jvalue a[{len(kinds) + 1}] = {{}};{fill} {call} }}')
    head += [f'enum {{ NATIVE_COUNT = {len(found)} }};', 'extern const Native g_natives[];']
    write(gen / 'natives.h', head)
    write(gen / 'natives.cpp', code + ['};'] + body)


def write(path, lines):  # keeps the date when nothing changed, so ninja doesn't rebuild
    text = '\n'.join(lines) + '\n'
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


# --- the guest side: OpenGL and friends as ARM functions that raise a trap

def gl_names(libs, ndk):
    inc = next((ndk / 'toolchains/llvm/prebuilt').iterdir()) / 'sysroot/usr/include'
    known = set()
    for f in ('GLES/gl.h', 'GLES/glext.h', 'GLES2/gl2.h', 'GLES2/gl2ext.h'):
        known |= set(re.findall(r'\b(gl[A-Z]\w+)\s*\(', (inc / f).read_text()))
    used = set()
    for data in libs.values():  # imported, or looked up by name while running
        used |= {m.decode() for m in re.findall(rb'(?<![\w])gl[A-Z]\w+(?=\0)', data)}
    return sorted(used & known)


def build_guest(names, args, gen, out):
    clang = next((NDK / 'toolchains/llvm/prebuilt').iterdir()) / 'bin/clang'
    base = [clang, '--target=armv7a-linux-androideabi24', '-marm', '-O2', '-Wall', '-Wno-pointer-to-int-cast', '-Wno-int-to-pointer-cast', '-Wl,-z,max-page-size=4096']
    (out / 'src').mkdir(parents=True, exist_ok=True)

    def stubs(name, traps):
        f = out / 'src' / f'{name}.S'
        write(f, ['.syntax unified', '.arm', '.text'] + [f'.globl {n}\n.type {n},%function\n{n}: svc #{t:#x}\n bx lr' for n, t in traps])
        run(*base, '-shared', '-nostdlib', f'-Wl,-soname,{name}.so', f, '-o', out / f'{name}.so')

    gl = [(n, TRAP_GL + i) for i, n in enumerate(names)]
    stubs('libGLESv2', gl)
    stubs('libGLESv1_CM', gl)
    stubs('libEGL', [('eglGetCurrentContext', 0x10008)])
    stubs('libjnigraphics', [('AndroidBitmap_getInfo', 0x10005), ('AndroidBitmap_lockPixels', 0x10006), ('AndroidBitmap_unlockPixels', 0x10007)])
    run(*base, '-shared', '-Wl,-soname,liblog.so', HERE / 'guest/log.c', '-o', out / 'liblog.so')
    # only what has to replace libc's: any other name (_start...) would hide the game's own
    exports = [f'-Wl,--export-dynamic-symbol={n}' for n in ('getaddrinfo', 'gethostbyname', 'gethostbyname2', '__system_property_get')]
    run(*base, '-fPIE', '-pie', *exports, '-D_GNU_SOURCE', HERE / 'guest/boot.c', '-o', out / 'boot')
    run(*base, '-shared', '-D_GNU_SOURCE', '-Wl,-soname,libguesttest.so', HERE / 'guest/test.c', '-lm', '-o', out / 'libguesttest.so')

    files = {'/system/bin/linker': DEPS / 'sys/linker', '/system/bin/app_process32': out / 'boot'}
    files |= {f'/system/lib/{n}.so': DEPS / f'sys/{n}.so' for n in ('libc', 'libm', 'libdl', 'libstdc++')}
    files |= {f'/system/lib/{n}.so': out / f'{n}.so' for n in ('liblog', 'libjnigraphics', 'libEGL', 'libGLESv1_CM', 'libGLESv2')}
    # the hash makes ninja see a change in an included file
    write(gen / 'sysdata.S', ['.section .rodata'] + [f'.balign 16\n.globl sys{i}\nsys{i}: .incbin "{f.resolve().as_posix()}"\n.globl sys{i}e\nsys{i}e: .byte 0 // {hashlib.sha1(f.read_bytes()).hexdigest()}' for i, f in enumerate(files.values())]
          + ['.section .note.GNU-stack,"",%progbits'])
    write(gen / 'sysfiles.cpp', ['#include "rt.h"', 'extern "C" {'] + [f'extern const uint8_t sys{i}[], sys{i}e[];' for i in range(len(files))]
          + ['}', 'const SysFile g_sys_files[] = {'] + [f'    {{"{p}", sys{i}, sys{i}e}},' for i, p in enumerate(files)] + ['    {}};'])


def build_host(abi, names, args, gen, build):
    b = build / abi
    defs = {'CMAKE_TOOLCHAIN_FILE': NDK / 'build/cmake/android.toolchain.cmake', 'ANDROID_ABI': abi, 'ANDROID_PLATFORM': 'android-26',
            'ANDROID_STL': 'c++_static', 'CMAKE_BUILD_TYPE': 'Release', 'GEN': gen, 'DEPS': DEPS, 'GAME_LIBS': ';'.join(names)}
    run('cmake', '-G', 'Ninja', '-S', HERE / 'runtime', '-B', b, *(f'-D{k}={v.as_posix() if isinstance(v, Path) else v}' for k, v in defs.items()))
    run('ninja', '-C', b)
    strip = next((NDK / 'toolchains/llvm/prebuilt').iterdir()) / 'bin/llvm-strip'
    (b / 'stripped').mkdir(exist_ok=True)
    out = {}
    for n in ['libbhrt.so', *names]:
        run(strip, '--strip-unneeded', b / n, '-o', b / 'stripped' / n)
        out[n] = (b / 'stripped' / n).read_bytes()
    return out


# --- the game's own bugs: patches/ holds the fixes, README.md says where they come from

def patch_game(args):
    """The original APK with patches/ applied and its libraries built in, not signed yet."""
    out = args.build / 'game'
    java = args.java / f'bin/java{EXE}'
    fixes = [HERE / 'patches/game.patch', *sorted((HERE / 'patches').glob('*.c'))]
    apk, stamp = args.build / 'patched.apk', args.build / 'patched.txt'
    sum_ = str(args.prefer64) + hashlib.sha1(b''.join(f.read_bytes() for f in [Path(__file__), args.apk, HERE / 'patches/objc.h', *fixes])).hexdigest()
    if apk.exists() and stamp.exists() and stamp.read_text() == sum_:
        return apk
    stamp.unlink(missing_ok=True)  # stopped halfway, it must not pass for a finished one
    shutil.rmtree(out, ignore_errors=True)
    tool = [java, '-Dline.separator=\n', '-Xmx3g', '-jar', DEPS / 'apktool.jar']
    run(*tool, 'd', '-f', '-q', '-p', args.build / 'framework', '-o', out, args.apk)
    # with no repository around, and the line ends as they are
    run('git', '-c', 'core.autocrlf=false', 'apply', '--whitespace=nowarn', fixes[0], cwd=out, env={**os.environ, 'GIT_CEILING_DIRECTORIES': str(out.parent)})
    shutil.copy(out / 'res/drawable/icon.png', out / 'res/drawable/icon_adaptive.png')  # for the patch's round icon
    if args.prefer64:
        m = out / 'AndroidManifest.xml'
        t = m.read_text(encoding='utf-8')
        assert t.count(' android:use32bitAbi="true"') == 1
        m.write_text(t.replace(' android:use32bitAbi="true"', ''), encoding='utf-8')
    libs = out / 'lib/armeabi-v7a'
    for name, at, old, new in (
        # paused, OpenAL looks every 5 ms whether it may go on: 50 will do (movw r0 before the call to usleep)
        ('libOpenAL.so', 0x4ac14, '880301e3', '50030ce3'),
        # the last font tried when one is missing: NotoSans-Bold, gone from new Androids, becomes Roboto-Regular
        ('libCoreGraphics.so', 0xbd408, '5875ffff', '8875ffff'),
        # new Androids write fonts.xml with line breaks around the file names, which the game kept: no font was found.
        # In place of a debug message: skip the leading blanks of the name (r3), end it at the next one, format the path
        ('libCoreGraphics.so', 0xc2ce8,
         '060000e380119fe518209de5021081e0003000e311304be51c301be524308de524209de55c0000eb'
         '000000e354119fe518209de5021081e024309de510008de510c09de50c108de50c10a0e10c209de5',
         '0000a0e311004be51c301be5000053e30900000a0010d3e5012041e2200052e301308332faffff3a'
         '0320a0e10110d2e4200051e3fcffff8a010042e50010a0e340219fe518c09de50c2082e0570000eb'),
        # and list a file once per weight, up to 36 times: each is loaded only the first time. The debug message's own function
        # makes way for that: it keeps a hash of every name in 4 KB more of stack, and a name already there becomes "-", no file
        ('libCoreGraphics.so', 0xc2b84, '48d04de2', '42dd4de2'),
        ('libCoreGraphics.so', 0xc2bd8, 'a90000eb', 'aa0000eb'),
        ('libCoreGraphics.so', 0xc2e84,
         '08d04de200482de90db0a0e128d04de2acc09fe50cc08fe00c308be508208be504000be508100be504001be5030050e310c08de51d0000ca000000e37c109fe5'
         '10209de5021081e00c304be208c08be200c083e508301be50c008de50cc09de508108de50c10a0e108209de5087cffeb001000e310000be510201be50c301be5'
         '0100a0e1',
         '1eff2fe10000a0e3411d4be2000081e51eff2fe1000053e31eff2f0117002de90000a0e30310a0e10120d1e4000052e38002601002008010faffff1a414d4be2'
         '001094e50120a0e1000052e30500000a02c194e700005ce1012042e2f9ffff1a18308fe2030000ea011081e2ff0f51e3001084b5010184b71700bde81eff2fe1'
         '2d000000'),
        # the list of online worlds: its service, cloud.theblockheads.net, no longer exists. Ours answers the same (website/docker/cloud.js).
        # Both texts and their lengths: the address, and the name looked up first (the game stood still 40 s when it wasn't found)
        ('libApplication.so', 0xf57ab1, b'https://cloud.theblockheads.net/api/challenge'.hex(), b'https://theblockheads.me/api/challenge'.ljust(45, b'\0').hex()),
        ('libApplication.so', 0xf927d4, '2d000000', '26000000'),
        ('libApplication.so', 0xf57a4e, b'cloud.theblockheads.net'.hex(), b'theblockheads.me'.ljust(23, b'\0').hex()),
        ('libApplication.so', 0xf92794, '17000000', '10000000'),
        # the search screen lists every world when it opens: it calls startSearch, not the text box, and an empty text also searches
        ('libApplication.so', 0x6218c0, 'f4f2e1ff', '6cf2e1ff'),
        ('libApplication.so', 0x61e710, '6e00009a', '00f020e3'),
        # online worlds were paid by the day: no "LOW WORLD CREDIT!" nor "add credit" (-[World canAddWorldCredit] always says no)
        ('libApplication.so', 0x5d2ab8, '104c2de908b08de2', '0000a0e31eff2fe1'),
        # the settings are read back after writing them. If they differed it slept and tried again without end, with everybody
        # who needs a setting waiting, the game's thread too. Now it tries once: what isn't saved stays marked for the next time
        ('libCoreFoundation.so', 0x1a67c8, '350300eb', '00f020e3'),
        ('libCoreFoundation.so', 0x1a67d8, 'caffff1a', '00f020e3'),
        # HTTPS with TLS 1.2 in place of 1.0, which today's servers refuse (call to TLSv1_2_client_method)
        ('libSecurity.so', 0x40d74, '7f6a00eb', '766a00eb')):
        lib, old, new = bytearray((libs / name).read_bytes()), bytes.fromhex(old), bytes.fromhex(new)
        assert lib[at:at + len(old)] == old and len(old) == len(new), name
        lib[at:at + len(new)] = new
        (libs / name).write_bytes(lib)
    clang = next((NDK / 'toolchains/llvm/prebuilt').iterdir()) / 'bin/clang'
    for c in fixes[1:]:
        run(clang, '--target=armv7a-linux-androideabi21', '-O2', '-shared', '-fPIC', '-Wl,-z,max-page-size=4096', f'-Wl,-soname,lib{c.stem}.so', c, '-llog', '-ldl', '-o', libs / f'lib{c.stem}.so')
    run(*tool, 'b', '-p', args.build / 'framework', out, '-o', apk)
    stamp.write_text(sum_)
    return apk


def build_java(args):
    """export/ as a .dex file."""
    out = args.build / 'export'
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    android = DEPS / 'platform/android.jar'
    run(args.java / f'bin/javac{EXE}', '-nowarn', '-Xlint:-options', '--release', '8', '-encoding', 'UTF-8', '-cp', android, '-d', out, *sorted((HERE / 'export').rglob('*.java')))
    run(args.java / f'bin/java{EXE}', '-cp', DEPS / 'build-tools/lib/d8.jar', 'com.android.tools.r8.D8', '--release', '--min-api', '21', '--lib', android, '--output', out, *sorted(out.rglob('*.class')))
    return (out / 'classes.dex').read_bytes()


def find_jdk():
    if os.environ.get('JAVA_HOME'):
        return Path(os.environ['JAVA_HOME'])
    if not shutil.which('javac'):
        return None
    # ask it: the one in PATH may be a launcher outside the JDK (Oracle's javapath on Windows)
    r = subprocess.run([shutil.which('javac'), '-J-XshowSettings:properties', '-version'], capture_output=True, text=True)
    m = re.search(r'java\.home = (.+)', r.stderr + r.stdout)
    return Path(m[1].strip()) if m else None


def main():
    p = argparse.ArgumentParser()
    for a in ('apk', 'out'):
        p.add_argument('--' + a, type=Path, required=True)
    p.add_argument('--java', type=Path, default=find_jdk(), help='the JDK')
    p.add_argument('--build', type=Path, default=HERE / 'build')
    p.add_argument('--x86', action='store_true', help='also for the x86_64 emulator')
    p.add_argument('--prefer64', action='store_true', help='phones that run both kinds use the translator, to show it')
    args = p.parse_args()
    if not args.java:
        p.error('no JDK found: set JAVA_HOME or pass --java')
    if not (DEPS / 'sys/linker').exists():
        p.error('run fetch_deps.py first')
    if hashlib.sha256(args.apk.read_bytes()).hexdigest() != ORIGINAL:
        p.error(f'{args.apk} is not the original The Blockheads 1.7.6 (sha256 {ORIGINAL})')
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ['PATH']  # cmake and ninja from requirements.txt
    for a in ('apk', 'out', 'java', 'build'):
        setattr(args, a, getattr(args, a).resolve())
    gen = args.build / 'gen'
    gen.mkdir(parents=True, exist_ok=True)

    src = zipfile.ZipFile(patch_game(args))
    libs = {i.filename.split('/')[-1]: src.read(i) for i in src.infolist() if i.filename.startswith('lib/armeabi-v7a/')}
    java = build_java(args)
    found = [m for d in [*(src.read(n) for n in src.namelist() if re.fullmatch(r'classes\d*\.dex', n)), java] for m in natives(d)]
    write_natives(found, gen)
    exports = {s.name for d in libs.values() for s in ELFFile(io.BytesIO(d)).get_section_by_name('.dynsym').iter_symbols() if s.name.startswith('Java_') and s['st_shndx'] != 'SHN_UNDEF'}
    declared = {f'Java_{mangle(c)}_{mangle(n)}' for c, n, *_ in found}
    print(f'{len(found)} native methods in the dex; exported by the libraries without a Java side: {sorted(e for e in exports if e.split("__")[0] not in declared)}')
    names = gl_names(libs, NDK)
    print(f'{len(names)} OpenGL functions')
    write(gen / 'gl_names.h', [f'X({n})' for n in names])
    build_guest(names, args, gen, args.build / 'guest')

    # dynarmic keeps some 2 KB of notes per translated block; with this, a good deal less
    git = ['git', '-C', DEPS / 'dynarmic', 'apply', HERE / 'patches/dynarmic.patch']
    if subprocess.run([*map(str, git), '-R', '--check'], capture_output=True).returncode:
        run(*git)
    abis = ['arm64-v8a'] + (['x86_64'] if args.x86 else [])
    host = {abi: build_host(abi, sorted(libs), args, gen, args.build) for abi in abis}

    tools = DEPS / 'build-tools'
    raw = args.build / 'raw.apk'
    with zipfile.ZipFile(raw, 'w') as z:
        for i in src.infolist():
            if i.filename.startswith('META-INF/') and re.search(r'\.(SF|RSA|DSA|EC|MF)$', i.filename):
                continue
            d = src.read(i)
            # the ARM libraries are mapped straight from the APK, so they can't be compressed
            z.writestr(zipfile.ZipInfo(i.filename), d, zipfile.ZIP_STORED if i.filename.startswith('lib/') else i.compress_type)
        z.writestr(zipfile.ZipInfo(f'classes{sum(n.startswith("classes") for n in src.namelist()) + 1}.dex'), java, zipfile.ZIP_DEFLATED)
        for abi, files in host.items():
            for n, d in files.items():
                z.writestr(zipfile.ZipInfo(f'lib/{abi}/{n}'), d, zipfile.ZIP_DEFLATED)
    aligned = args.build / 'aligned.apk'
    run(tools / f'zipalign{EXE}', '-f', '-P', '16', '4', raw, aligned)
    key = HERE / 'debug.keystore'
    if not key.exists():
        run(args.java / f'bin/keytool{EXE}', '-genkeypair', '-keystore', key, '-storepass', 'android', '-keypass', 'android', '-alias', 'debug',
            '-keyalg', 'RSA', '-keysize', '2048', '-validity', '10000', '-dname', 'CN=Android Debug')
    run(args.java / f'bin/java{EXE}', '-jar', tools / 'lib/apksigner.jar', 'sign', '--ks', key, '--ks-pass', 'pass:android', '--v1-signing-enabled', 'true', '--out', args.out, aligned)
    print(args.out, args.out.stat().st_size)


if __name__ == '__main__':
    main()
