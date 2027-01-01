"""Builds one APK of the game that runs on 32-bit and on 64-bit-only Android phones.

The game's ARM libraries stay as they are, for phones that can run them. Next to them
goes a 64-bit set with the same names, which runs those same libraries through runtime/.

  pip install -r requirements.txt
  python fetch_deps.py
  python build_split.py --apk The_Blockheads-1.7.6.apk --out TheBlockheads-armv7-arm64.apk

--apk is your own copy of the game. Needs git and a JDK (17 or newer): the one in JAVA_HOME or PATH, or --java.
"""
import argparse, hashlib, io, os, re, shutil, struct, subprocess, sys, zipfile
from collections import Counter
from pathlib import Path
from patching import binary, edits, profile, providers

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


def natives(dex, classes=None):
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
        if classes is not None:
            classes[type_(cls)] += 1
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


def game_natives(apk, classes=None):
    return [m for n in apk.namelist() if re.fullmatch(r'classes\d*\.dex', n)
            for m in natives(apk.read(n), classes)]


def check_classes(stock, selected):
    # The pinned APK already repeats some classes across its three game DEX files.
    for descriptor, count in selected.items():
        if count > max(1, stock[descriptor]):
            raise ValueError(f'Duplicate DEX class: {descriptor}')


def check_bindings(modules, stock, found, exports, constructors):
    """Require explicit, unambiguous JNI exports for new game and helper declarations."""
    def signature(method):
        c, n, types, ret = method
        return f'{c}.{n}({"".join(types)}){ret}'

    original = {signature(m) for m in stock}
    if not original.issubset(map(signature, found)):
        raise ValueError('Missing stock native declaration')
    added = {signature(m): m for m in found if signature(m) not in original}
    expected = {}
    unused = set()
    for module in modules:
        if not module.library:
            continue
        lib = f'lib{module.library}.so'
        initialization = set()
        if lib in constructors:
            initialization.add('constructor')
        if 'JNI_OnLoad' in exports.get(lib, set()):
            initialization.add('JNI_OnLoad')
        if initialization != set(module.initialization):
            raise ValueError(f'{lib}: expected {module.initialization}, found {sorted(initialization)}')
        unused.update((lib, sym) for sym in exports[lib] if sym.startswith('Java_'))
        for method in module.jni:
            if method in expected:
                raise ValueError(f'Duplicate JNI owner: {method}')
            expected[method] = lib
    if added.keys() != expected.keys():
        raise ValueError(f'Unexpected or missing JNI declarations: {sorted(added.keys() ^ expected.keys())}')
    for sig, (c, n, types, _) in added.items():
        short = f'Java_{mangle(c)}_{mangle(n)}'
        long = short + '__' + mangle(''.join(types))
        overloaded = sum(1 for cls, name, *_ in found if (cls, name) == (c, n)) > 1
        matches = [(lib, sym) for lib, names in exports.items() for sym in (short, long) if sym in names]
        if len(matches) != 1 or matches[0][0] != expected[sig] or (overloaded and matches[0][1] != long):
            raise ValueError(f'{sig}: missing or ambiguous JNI export in {expected[sig]}')
        unused.remove(matches[0])
    if unused:
        raise ValueError(f'Undeclared JNI exports: {sorted(unused)}')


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

def patch_game(args, patch, sources, enabled, selection=None):
    """The original APK with patches/ applied and its libraries built in, not signed yet."""
    out = args.build / 'game'
    java = args.java / f'bin/java{EXE}'
    apk, stamp = args.build / 'patched.apk', args.build / 'patched.txt'
    modules = selection.modules if selection else []
    inputs = [Path(__file__), *sorted((HERE / 'patching').glob('*.py')), args.apk,
              HERE / 'patches/objc.h', patch, *sources]
    for module in modules:
        inputs.extend(module.inputs())
    digest = hashlib.sha256(repr((args.profile, args.prefer64, sorted(enabled))).encode())
    if selection:
        digest.update(selection.report().encode())
    for f in inputs:
        digest.update(str(f).encode())
        digest.update(hashlib.sha256(f.read_bytes()).digest())
    sum_ = digest.hexdigest()
    if apk.exists() and stamp.exists() and stamp.read_text() == sum_:
        return apk
    stamp.unlink(missing_ok=True)  # stopped halfway, it must not pass for a finished one
    shutil.rmtree(out, ignore_errors=True)
    tool = [java, '-Dline.separator=\n', '-Xmx3g', '-jar', DEPS / 'apktool.jar']
    run(*tool, 'd', '-f', '-q', '-p', args.build / 'framework', '-o', out, args.apk)
    # with no repository around, and the line ends as they are
    run('git', '-c', 'core.autocrlf=false', 'apply', '--whitespace=nowarn', patch, cwd=out, env={**os.environ, 'GIT_CEILING_DIRECTORIES': str(out.parent)})
    if 'adaptive-icon' in enabled:
        shutil.copy(out / 'res/drawable/icon.png', out / 'res/drawable/icon_adaptive.png')
    edits.apply(out, modules)
    if args.prefer64:
        m = out / 'AndroidManifest.xml'
        t = m.read_text(encoding='utf-8')
        assert t.count(' android:use32bitAbi="true"') == 1
        m.write_text(t.replace(' android:use32bitAbi="true"', ''), encoding='utf-8')
    libs = out / 'lib/armeabi-v7a'
    binary.apply(libs, enabled, modules)
    clang = next((NDK / 'toolchains/llvm/prebuilt').iterdir()) / 'bin/clang'
    base = [clang, '--target=armv7a-linux-androideabi21', '-O2', '-shared', '-fPIC', '-Wl,-z,max-page-size=4096']
    for c in sources:
        run(*base, f'-Wl,-soname,lib{c.stem}.so', '-I', HERE / 'patches', c, '-llog', '-ldl', '-o', libs / f'lib{c.stem}.so')
    for module in modules:
        if not module.library:
            continue
        dest = libs / f'lib{module.library}.so'
        if dest.exists():
            raise ValueError(f'Refusing to overwrite {dest.name}')
        includes = [f'-I{path}' for path in sorted({h.parent for h in module.headers})]
        run(*base, f'-Wl,-soname,{dest.name}', '-Wl,--no-undefined', *includes,
            *module.cflags, *module.sources, *module.ldlibs, '-o', dest)
    run(*tool, 'b', '-p', args.build / 'framework', out, '-o', apk)
    stamp.write_text(sum_)
    return apk


def build_java(args, sources):
    """export/ as a .dex file."""
    out = args.build / 'export'
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    android = DEPS / 'platform/android.jar'
    run(args.java / f'bin/javac{EXE}', '-nowarn', '-Xlint:-options', '--release', '8', '-encoding', 'UTF-8', '-cp', android, '-d', out, *sources)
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
        p.add_argument('--' + a, type=Path)
    p.add_argument('--java', type=Path, help='the JDK')
    p.add_argument('--build', type=Path, default=HERE / 'build')
    p.add_argument('--profile', choices=('split', 'upstream', 'candidate'), default='split',
                   help='full split (default), upstream originals, or experimental efficiency baseline')
    p.add_argument('--disable', action='append', default=[], metavar='FEATURE',
                   help='select stock behavior for a feature (repeatable)')
    p.add_argument('--provider', action='append', default=[], metavar='FEATURE=PROVIDER',
                   help='select moyai, stock, or a registered replacement (repeatable)')
    p.add_argument('--show-selection', action='store_true', help='print the resolved JSON report without building')
    p.add_argument('--list-patches', action='store_true', help='list selectable features and exit')
    p.add_argument('--verify-patches', action='store_true', help='verify the upstream split without building')
    p.add_argument('--x86', action='store_true', help='also for the x86_64 emulator')
    p.add_argument('--prefer64', action='store_true', help='phones that run both kinds use the translator, to show it')
    args = p.parse_args()
    try:
        selection = providers.resolve(args.profile, args.disable, args.provider)
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    if args.list_patches or args.verify_patches:
        if args.disable or args.provider or args.show_selection:
            p.error('use --show-selection separately from --list-patches and --verify-patches')
        if args.list_patches:
            print(*sorted(selection.providers), sep='\n')
        if args.verify_patches:
            try:
                profile.verify()
            except (ValueError, OSError) as exc:
                p.error(str(exc))
            print('Full split matches upstream: game.patch, native hooks, Java loader and binary edits.')
        return
    if args.show_selection:
        print(selection.report(), end='')
        return
    if not args.apk or not args.out:
        p.error('--apk and --out are required for a build')
    args.java = args.java or find_jdk()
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

    from elftools.elf.elffile import ELFFile
    enabled = selection.enabled
    selected = args.build / 'selected'
    selected.mkdir(exist_ok=True)
    if args.profile == 'upstream':
        for name in ('display.c', 'fixes.c', 'game.patch', 'Screen.java'):
            (selected / name).unlink(missing_ok=True)
        patch = HERE / 'patches/game.patch'
        sources = sorted((HERE / 'patches').glob('*.c'))
        java = sorted((HERE / 'export').rglob('*.java'))
    else:
        try:
            patch, sources, java = profile.prepare(args.build, enabled, selection.libraries,
                                                   display=selection.providers['display'])
        except (ValueError, OSError) as exc:
            p.error(str(exc))
    for module in selection.modules:
        java.extend(module.java)
    (selected / 'selection.json').write_text(selection.report(), encoding='utf-8')
    src = zipfile.ZipFile(patch_game(args, patch, sources, enabled, selection))
    libs = {i.filename.split('/')[-1]: src.read(i) for i in src.infolist() if i.filename.startswith('lib/armeabi-v7a/')}
    # The last DEX can now contain native declarations too. Scan the same bytes we package.
    helper = build_java(args, java)
    classes, original_classes = Counter(), Counter()
    found = game_natives(src, classes) + natives(helper, classes)
    with zipfile.ZipFile(args.apk) as stock:
        original_methods = game_natives(stock, original_classes)
    check_classes(original_classes, classes)
    symbols, constructors = {}, set()
    for name, data in libs.items():
        elf = ELFFile(io.BytesIO(data))
        if elf.get_section_by_name('.init_array'):
            constructors.add(name)
        symbols[name] = {s.name for s in elf.get_section_by_name('.dynsym').iter_symbols()
                         if s.name.startswith(('Java_', 'JNI_')) and s['st_shndx'] != 'SHN_UNDEF'
                         and s['st_info']['bind'] in ('STB_GLOBAL', 'STB_WEAK')
                         and s['st_other']['visibility'] in ('STV_DEFAULT', 'STV_PROTECTED')}
    check_bindings(selection.modules, original_methods, found, symbols, constructors)
    write_natives(found, gen)
    exports = {s for names in symbols.values() for s in names if s.startswith('Java_')}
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
        z.writestr(zipfile.ZipInfo(f'classes{sum(n.startswith("classes") for n in src.namelist()) + 1}.dex'), helper, zipfile.ZIP_DEFLATED)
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
