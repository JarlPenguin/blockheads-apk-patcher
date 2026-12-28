"""Compares what is inside two APKs, leaving out the signature, which is different for everyone who builds.

Usage: python compare.py mine.apk theirs.apk
"""
import re
import sys
import zipfile

SIGNATURE = re.compile(r'META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))')


def files(path):
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if not SIGNATURE.fullmatch(n)]
        if len(names) != len(set(names)):
            sys.exit(f'{path}: the same file name appears twice inside, do not trust it')
        return {n: z.read(n) for n in names}


a, b = (files(p) for p in sys.argv[1:3])
different = sorted(n for n in a.keys() | b.keys() if a.get(n) != b.get(n))
for n in different:
    print('only in the first: ' if n not in b else 'only in the second:' if n not in a else 'different:         ', n)
print(f'{len(different)} of {len(a.keys() | b.keys())} files differ' if different else f'SAME: all {len(a)} files are identical')
sys.exit(bool(different))
