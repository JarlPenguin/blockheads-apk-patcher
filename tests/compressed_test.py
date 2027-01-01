"""Run by tests/run.py. compressed() of patches/fixes.c, with its own numbers, on the kinds of data the game packs."""
import base64
import random
import re
import zlib
from pathlib import Path

source = (Path(__file__).resolve().parent.parent / 'patches/fixes.c').read_text(encoding='utf-8')
packed, text, mixed = map(int, re.search(r'return sum < (\d+) \? 3 : sum < (\d+) \? 2 : sum < (\d+);', source).groups())


def compressed(p):
    if len(p) < 4096:
        return 0
    seen = [0] * 256
    for i in range(3072):
        seen[p[len(p) * i // 3072]] += 1
    total = sum(n * n for n in seen)
    return 3 if total < packed else 2 if total < text else int(total < mixed)


r = random.Random(1)
words = [bytes(r.choices(b'abcdefghijklmnopqrstuvwxyz', k=r.randint(3, 9))) for _ in range(500)]
plain = b''.join(b'<key>%s</key><integer>%d</integer>\n' % (r.choice(words), r.randrange(99)) for _ in range(9000))
done = zlib.compress(plain)
for size in 4096, 20000, len(done):
    assert compressed(done[:size]) == 3, size
    assert compressed(base64.b64encode(done[:size])) == 2, size
assert compressed(plain) == 0 and compressed(bytes(50000)) == 0 and compressed(done[:4095]) == 0
print('compressed_test: OK')
