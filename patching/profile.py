"""Select upstream features across the decoded APK, ARM libraries and Java loader."""
from pathlib import Path

from . import binary, native, smali

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'patches'
JAVA = ROOT / 'export' / 'moyai'

# The order matters: fixes wraps display's drawFrame, and export moves LAN's rows.
LIBRARIES = {
    'display': {'display'},
    'fixes': set(native.FEATURES),
    'lan': {'lan'},
    'drawfix': {'drawfix'},
    'exportworld': {'export'},
}
FEATURES = sorted(set(smali.FEATURES).union(binary.FEATURES, *LIBRARIES.values()))


def libraries(enabled):
    return [name for name, features in LIBRARIES.items() if features & enabled]


def screen_source(enabled, order=None):
    """Keep the upstream class intact in the checkout and edit only a build copy."""
    source = (JAVA / 'Screen.java').read_bytes()

    def array(names):
        return ('new String[] {' + ', '.join(f'"{name}"' for name in names) + '}').encode()

    if source.count(array(LIBRARIES)) != 1:
        raise ValueError('Screen.java library list changed; review the load order in patching/profile.py')
    source = source.replace(array(LIBRARIES), array(libraries(enabled) if order is None else order))
    if 'display' not in enabled:
        # LAN still needs Screen.game, and page() may need root for window measurements.
        start = source.index(b'        cover(a.getWindow());')
        end = source.index(b'\n    }', start)
        source = source[:start] + source[end + 1:]
    return source


def verify():
    binary.verify()
    native.verify()
    smali.verify()
    if screen_source(set(FEATURES)) != (JAVA / 'Screen.java').read_bytes():
        raise ValueError('The selected Java loader differs from upstream')
    if set(LIBRARIES) != {p.stem for p in PATCHES.glob('*.c')}:
        raise ValueError('Native sources changed; review the library list in patching/profile.py')
    if set(java_sources(set(FEATURES), JAVA / 'Screen.java')) != set((ROOT / 'export').rglob('*.java')):
        raise ValueError('Java sources changed; review patching/profile.py')


def java_sources(enabled, screen):
    java = [screen]
    if 'lan' in enabled:
        java.append(JAVA / 'Lan.java')
    if 'export' in enabled:
        java.extend([JAVA / 'ExportActivity.java', JAVA / 'WorldFile.java'])
    return sorted(java, key=lambda p: p.name)


def prepare(build, enabled, order=None):
    """Return the patch, native sources and Java sources for this build only."""
    unknown = enabled.difference(FEATURES)
    if unknown:
        raise ValueError(f'Unknown features: {sorted(unknown)}')
    verify()
    generated = build / 'selected'
    generated.mkdir(parents=True, exist_ok=True)
    patch = generated / 'game.patch'
    patch.write_bytes(smali.compose(enabled))
    selected = libraries(enabled)
    fixes = generated / 'fixes.c'
    if 'fixes' in selected:
        fixes.write_bytes(native.compose(enabled))
    else:
        fixes.unlink(missing_ok=True)
    sources = [fixes if name == 'fixes' else PATCHES / f'{name}.c' for name in selected]
    screen = generated / 'Screen.java'
    screen.write_bytes(screen_source(enabled, order))
    return patch, sources, java_sources(enabled, screen)
