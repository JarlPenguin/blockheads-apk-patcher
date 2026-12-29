"""Partition game.patch by feature, preserving the original file and hunk order."""
import re
from pathlib import Path

PATCHES = Path(__file__).resolve().parents[1] / 'patches'
ORIGINAL = PATCHES / 'game.patch'
PARTS = PATCHES / 'upstream' / 'smali'

# One owner per hunk. Only the manifest and the first activity hunk contain
# several features in the same edit; their shared context stays in one place.
OWNERS = {
    'AndroidManifest.xml': ('manifest',) * 3,
    'apktool.yml': ('target-sdk',),
    'icon.xml': ('adaptive-icon',),
    'strings.xml': ('export',),
    'shortcuts.xml': ('export',),
    'MainThread.smali': ('run-loop',),
    'BackgroundLibraryLoader$1.smali': ('core',),
    'BackgroundLibraryLoader.smali': ('loader-exit',),
    'VerdeActivity.smali': ('activity', 'core', 'pause'),
    'GLSurfaceView$1$1.smali': ('startup-gl',) * 2,
    'GLSurfaceView$1.smali': ('startup-gl',),
    'GLSurfaceView.smali': ('startup-gl', 'gl-wait'),
    'AndroidAudioManager.smali': ('audio-wait',),
    'Window$WindowDialog.smali': ('display',),
    'RunLoop$1.smali': ('run-loop',),
    'BlockheadsWebView$4.smali': ('welcome',),
    'BlockheadsWebView$BlockheadsWebViewClient.smali': ('webview-rescue',),
    'BlockheadsWebView.smali': ('webview-insets', 'welcome', 'webview-insets'),
}
ATTRIBUTES = {'audio-capture': 'allowAudioPlaybackCapture', 'fragile-user-data': 'hasFragileUserData',
              'cleartext-traffic': 'usesCleartextTraffic'}
FILES = {owner for owners in OWNERS.values() for owner in owners}
SHARED = {'core', 'manifest', 'activity'}
FEATURES = tuple(sorted((FILES - SHARED) | ATTRIBUTES.keys() | {'back-button', 'join-link'}))


def sections(data):
    for section in re.split(rb'(?=^diff --git )', data, flags=re.M)[1:]:
        header, *hunks = re.split(rb'(?=^@@ )', section, flags=re.M)
        yield header.split()[2].split(b'/')[-1].decode(), header, hunks


def split(source):
    parts = {name: b'' for name in FILES}
    seen = set()
    for name, header, hunks in sections(source):
        if name in seen or name not in OWNERS:
            raise ValueError(f'New or duplicate patch target: {name}; review OWNERS')
        seen.add(name)
        owners = OWNERS[name]
        for owner in dict.fromkeys(owners):
            parts[owner] += header + b''.join(h for key, h in zip(owners, hunks, strict=True) if key == owner)
    if seen != OWNERS.keys():
        raise ValueError(f'Missing patch targets: {sorted(OWNERS.keys() - seen)}')
    return parts


def manifest(lines, enabled):
    """Keep the ABI changes; revert disabled changes even on shared XML lines."""
    for line in lines:
        if line.startswith(b'+    <application '):
            for feature, attr in ATTRIBUTES.items():
                if feature not in enabled:
                    line = line.replace(f' android:{attr}="true"'.encode(), b'')
        elif line[:1] in (b'-', b'+') and b'apportable.abi_list' not in line and b'<application ' not in line:
            if b'VerdeActivity' in line:
                owner = 'display'
            elif b'android.app.shortcuts' in line or b'moyai.ExportActivity' in line:
                owner = 'export'
            elif line[1:].strip().startswith((b'<data ', b'<intent-filter>', b'</intent-filter>',
                                              b'<action ', b'<category ')):
                owner = 'join-link'
            else:
                raise ValueError(f'Unassigned manifest edit: {line!r}')
            if owner not in enabled:
                if line.startswith(b'+'):
                    continue
                line = b' ' + line[1:]
        yield line


def activity(lines, enabled):
    # Git aligned onBackPressed's .locals and blank lines with the old height
    # getter. Separate the methods in the post-image before selecting either.
    back, display = 'back-button' in enabled, 'display' in enabled
    if back and display:
        return lines
    if not back and not display:
        return []
    old = [line[1:] for line in lines if not line.startswith(b'+')]
    new = [line[1:] for line in lines if not line.startswith(b'-')]
    height = b'.method public getSplashScreenHeight()I\n'
    start = old.index(height)
    if old[:start] != new[:start] or old[-3:] != new[-3:]:
        raise ValueError('Unexpected context around the splash getters')
    prefix = [b' ' + line for line in old[:start]]
    if back:
        return (prefix + [b'+' + line for line in new[start:new.index(height)]]
                + [b' ' + line for line in old[start:start + 3]])
    return (prefix + [b'-' + line for line in old[start:-3]]
            + [b'+' + line for line in new[new.index(height):-3]] + [b' ' + line for line in old[-3:]])


def compose(enabled):
    """Merge selected hunks before git apply, updating offsets for omitted edits."""
    headers = {}
    chosen = {name: [] for name in OWNERS}
    for owner in (FILES & enabled) | SHARED:
        for name, header, hunks in sections((PARTS / f'{owner}.patch').read_bytes()):
            headers[name] = header
            for hunk in hunks:
                title, *lines = hunk.splitlines(keepends=True)
                start = int(title.split()[1].split(b',')[0][1:])
                chosen[name].append((start, owner, title, lines))

    result = []
    for name, hunks in chosen.items():
        body = []
        delta = 0
        for start, owner, title, lines in sorted(hunks):
            if owner == 'manifest':
                lines = list(manifest(lines, enabled))
            elif owner == 'activity':
                lines = activity(lines, enabled)
            removed = sum(line.startswith(b'-') for line in lines)
            added = sum(line.startswith(b'+') for line in lines)
            if not (added or removed):
                continue
            pos = start + delta if start else 1
            counts = f'@@ -{start},{len(lines)-added} +{pos},{len(lines)-removed} @@'.encode()
            body.append(counts + title.split(b'@@', 2)[2])
            body.extend(lines)
            delta += added - removed
        if body:
            result.extend([headers[name], *body])
    return b''.join(result)


def verify():
    source = ORIGINAL.read_bytes()
    if {p.stem for p in PARTS.glob('*.patch')} != FILES:
        raise ValueError('Missing or unexpected smali fragments; review patches/upstream/smali')
    for owner, data in split(source).items():
        if (PARTS / f'{owner}.patch').read_bytes() != data:
            raise ValueError(f'{owner}.patch differs from patches/game.patch; review the upstream split')
    if compose(set(FEATURES)) != source:
        raise ValueError('Full smali selection differs from patches/game.patch')


if __name__ == '__main__':
    PARTS.mkdir(parents=True, exist_ok=True)
    for owner, data in split(ORIGINAL.read_bytes()).items():
        (PARTS / f'{owner}.patch').write_bytes(data)
    verify()
