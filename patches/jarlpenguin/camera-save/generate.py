"""Assemble the 1.7.6 camera edits and check or regenerate armv7.txt."""
import argparse
import difflib
import os
import struct
import subprocess
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
TABLE = HERE / 'armv7.txt'
NDK = Path(os.environ.get('ANDROID_NDK_HOME', HERE.parents[2] / 'deps/ndk'))

# Each original instruction reserves exactly one replacement slot. Keep these
# independent of the assembler so a misplaced .org cannot widen the patch.
ORIGINAL = {
    0x2565c4: (0xe51b002c, 0xe59d1050, 0xe1500001),
    0x2567dc: (0xea000000, 0xeaffffff),
    0x5c35cc: (0xe59f01c0,),
    0x5c35d4: (0xe7900001,),
    0x5c35f8: (0xe58d0050,),
    0x5c3600: (0xe59dc050, 0xe58d204c, 0xe58d3048),
    0x5c3614: (0xe59d1048, 0xe5912000, 0xe0800002, 0xe5900000,
               0xe59d204c, 0xe5921000, 0xe59d3050, 0xe12fff33),
    0x93c888: (0xe59f3114, 0xe7933002, 0xe1a0c003),
    0x93c8c0: (0xe300a000, 0xe50b0028),
    0x93c8e8: (0xe51b2028, 0xe50b201c, 0xe50b1020, 0xe5900000, 0xe51b1030, 0xe5911000,
               0xe58d8034, 0xe58d3030, 0xe58da02c, 0xe58dc028, 0xe58de024, 0xe58d4020,
               0xe58d501c, 0xe58d6018, 0xe58d7014, 0xe12fff34, 0xe51b101c, 0xe51b202c,
               0xe5923000, 0xe58d1010, 0xe1a01003, 0xe59d2018, 0xe59d3014, 0xe59dc010,
               0xe58dc000, 0xe59de034, 0xe58de004, 0xe59d402c, 0xe58d4008, 0xe59d5030),
}


def assemble(ndk):
    tools = next(ndk.glob('toolchains/llvm/prebuilt/*/bin'), None)
    if not tools:
        raise SystemExit(f'No NDK toolchain under {ndk}; run fetch_deps.py or set ANDROID_NDK_HOME')
    exe = '.exe' if os.name == 'nt' else ''
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / 'camera.o'
        image = Path(tmp) / 'camera.bin'
        subprocess.run([tools / ('clang' + exe), '--target=armv7a-linux-androideabi26', '-marm',
                        '-c', HERE / 'camera-save.S', '-o', obj], check=True)
        # Resolve the cross-function BL before reading instruction words.
        subprocess.run([tools / ('ld.lld' + exe), '-Ttext=0', '--oformat=binary', '--entry=0',
                        obj, '-o', image], check=True)
        return image.read_bytes()


def render(image):
    lines = ['# Generated from camera-save.S by generate.py. See README.md.',
             '# libApplication.so (1.7.6 ARMv7): file offset, original word, replacement word.']
    end = 0
    for start, words in ORIGINAL.items():
        if start < end or start % 4 or image.count(b'\0', end, start) != start - end:
            raise ValueError(f'Unexpected assembly layout before {start:#x}')
        end = start + 4 * len(words)
        if end > len(image):
            raise ValueError(f'Truncated assembly at {start:#x}')
        lines.append('')
        for at, old in zip(range(start, end, 4), words):
            new, = struct.unpack_from('<I', image, at)
            if not new:  # .org padding inside a reserved range
                raise ValueError(f'Missing instruction at {at:#x}')
            lines.append(f'{at:06x} {old:08x} {new:08x}')
    if len(image) != end:
        raise ValueError(f'Unexpected assembly after {end:#x}')
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='replace the table instead of checking it')
    args = parser.parse_args()
    generated = render(assemble(NDK))
    if args.write:
        TABLE.write_bytes(generated.encode('ascii'))
    else:
        current = TABLE.read_bytes().decode('ascii')
        if current != generated:
            raise SystemExit(''.join(difflib.unified_diff(current.splitlines(True), generated.splitlines(True),
                                                          'armv7.txt', 'assembled')))
