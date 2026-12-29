"""Split libfixes into per-feature bodies and registrations, keeping one JNI_OnLoad."""
import re
from pathlib import Path

PATCHES = Path(__file__).resolve().parents[1] / 'patches'
ORIGINAL = PATCHES / 'fixes.c'
PARTS = PATCHES / 'upstream' / 'native'
FEATURES = ('more-games', 'music', 'sounds', 'privacy', 'selection',
            'join-link', 'email', 'paint', 'signs', 'welcome')
INSTALL = b'/* JNI_OnLoad */\n'


def split(source):
    """Regenerate with `python -m patching.native` after reviewing an upstream update."""
    header, *bodies = re.split(rb'(?=^/\* --- )', source, flags=re.M)
    bodies[-1], onload = bodies[-1].split(b'#define FIX(', 1)
    onload, tail = onload.rsplit(b'    return JNI_VERSION_1_6;', 1)
    # Keep URI setup with links, and include the EGL lookup before the paint hook.
    head, *installs = re.split(rb'(?=^    (?:FIX\("|void \*egl = ))', onload, flags=re.M)
    parts = {'common.c.in': header + b'@BODIES@\n#define FIX(' + head +
             b'@INSTALLS@\n    return JNI_VERSION_1_6;' + tail}
    for name, body, install in zip(FEATURES, bodies, installs, strict=True):
        if install.count(b'FIX("') != 1:
            raise ValueError(f'Unexpected registrations for {name}; review fixes.c')
        parts[name + '.inc'] = body + INSTALL + install
    return parts


def compose(enabled):
    bodies, installs = [], []
    for name in FEATURES:
        if name in enabled:
            body, install = (PARTS / (name + '.inc')).read_bytes().split(INSTALL)
            bodies.append(body)
            installs.append(install)
    template = (PARTS / 'common.c.in').read_bytes()
    return template.replace(b'@BODIES@\n', b''.join(bodies)).replace(b'@INSTALLS@\n', b''.join(installs))


def verify():
    source = ORIGINAL.read_bytes()
    if {p.stem for p in PARTS.glob('*.inc')} != set(FEATURES):
        raise ValueError('Missing or unexpected native fragments; review patches/upstream/native')
    for name, content in split(source).items():
        if (PARTS / name).read_bytes() != content:
            raise ValueError(f'{name} differs from patches/fixes.c; review the upstream split')
    if compose(set(FEATURES)) != source:
        raise ValueError('Full native selection differs from patches/fixes.c')


if __name__ == '__main__':
    PARTS.mkdir(parents=True, exist_ok=True)
    for name, content in split(ORIGINAL.read_bytes()).items():
        (PARTS / name).write_bytes(content)
    verify()
