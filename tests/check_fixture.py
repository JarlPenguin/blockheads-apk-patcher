"""Check the three signed APK payloads from the Back provider experiment."""
import argparse
import hashlib
import io
import re
import sys
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from elftools.elf.elffile import ELFFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_split import game_natives

ARM = 'armeabi-v7a'
LIB = 'libbackfixture.so'
PROBE = 'Java_fixture_BackFixture_ready'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def payload(apk):
    names = apk.namelist()
    require(len(names) == len(set(names)), 'Duplicate APK entry')
    return {n: (apk.getinfo(n).compress_type, hashlib.sha256(apk.read(n)).digest())
            for n in names if not re.fullmatch(r'META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))', n)}


def differences(a, b):
    return {name for name in a.keys() | b.keys() if a.get(name) != b.get(name)}


def exports(elf):
    return {s.name for s in elf.get_section_by_name('.dynsym').iter_symbols()
            if s['st_shndx'] != 'SHN_UNDEF'}


def check_library(control, apk, abi):
    machine = {ARM: 'EM_ARM', 'arm64-v8a': 'EM_AARCH64', 'x86_64': 'EM_X86_64'}[abi]
    path = f'lib/{abi}/{LIB}'
    data = apk.read(path)
    elf = ELFFile(io.BytesIO(data))
    require(elf['e_machine'] == machine and elf.elfclass == (32 if abi == ARM else 64), path)
    dynamic = elf.get_section_by_name('.dynamic')
    needed = {t.needed for t in dynamic.iter_tags('DT_NEEDED')}
    require([t.soname for t in dynamic.iter_tags('DT_SONAME')] == [LIB], f'Wrong SONAME: {path}')
    require('JNI_OnLoad' in exports(elf), f'No loader: {path}')
    if abi == ARM:
        require(apk.getinfo(path).compress_type == ZIP_STORED, 'Compressed ARM probe')
        require(PROBE in exports(elf) and elf.get_section_by_name('.init_array'), 'Missing probe or constructor')
        require(needed <= {'libc.so', 'libdl.so', 'libm.so'}, f'Unexpected dependencies: {needed}')
    else:
        runtime = f'lib/{abi}/libbhrt.so'
        before = exports(ELFFile(io.BytesIO(control.read(runtime))))
        after = exports(ELFFile(io.BytesIO(apk.read(runtime))))
        require('libbhrt.so' in needed and after - before == {PROBE} and not before - after,
                f'Unexpected change to translator exports: {abi}')
        require(PROBE not in exports(elf) and b'bhrt_load\0' in data, f'Unexpected proxy: {path}')


def check(control, disabled, fixture):
    full, off, test = map(payload, (control, disabled, fixture))
    require(differences(full, off) == {'classes.dex'}, 'Disabling Back changed unrelated files')
    abis = {n.split('/')[1] for n in full if n.startswith('lib/')}
    require({ARM, 'arm64-v8a'} <= abis, 'Missing ARM control libraries')
    expected = {'classes.dex', 'classes4.dex'}
    for abi in abis:
        path = f'lib/{abi}/{LIB}'
        require(path not in full, 'Fixture leaked into control')
        expected.add(path)
        if abi != ARM:
            expected.add(f'lib/{abi}/libbhrt.so')
        check_library(control, fixture, abi)
    changed = differences(full, test)
    require(changed == expected, f'Unexpected payload difference: {changed ^ expected}')
    require(test['classes.dex'] != off['classes.dex'], 'Missing replacement in activity DEX')
    require(game_natives(fixture) == game_natives(control) + [('fixture/BackFixture', 'ready', [], 'Z')],
            'Native method list changed beyond the probe')
    print('Back fixture verified:', ', '.join(sorted(changed)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('control', 'disabled', 'fixture'):
        parser.add_argument(key)
    args = parser.parse_args()
    with ZipFile(args.control) as control, ZipFile(args.disabled) as disabled, ZipFile(args.fixture) as fixture:
        check(control, disabled, fixture)
