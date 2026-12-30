"""Checked replacements in the original 1.7.6 ARM libraries, in upstream order."""
import hashlib
import json
import re
from pathlib import Path


GROUPS = {
    'paused-audio': (
        # paused, OpenAL looks every 5 ms whether it may go on: 50 will do (movw r0 before the call to usleep)
        ('libOpenAL.so', 0x4ac14, '880301e3', '50030ce3'),
    ),
    'fonts': (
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
    ),
    'server-directory': (
        # the list of online worlds: its service, cloud.theblockheads.net, no longer exists. Ours answers the same (website/docker/cloud.js).
        # Both texts and their lengths: the address, and the name looked up first (the game stood still 40 s when it wasn't found)
        ('libApplication.so', 0xf57ab1, b'https://cloud.theblockheads.net/api/challenge'.hex(), b'https://theblockheads.me/api/challenge'.ljust(45, b'\0').hex()),
        ('libApplication.so', 0xf927d4, '2d000000', '26000000'),
        ('libApplication.so', 0xf57a4e, b'cloud.theblockheads.net'.hex(), b'theblockheads.me'.ljust(23, b'\0').hex()),
        ('libApplication.so', 0xf92794, '17000000', '10000000'),
        # the search screen lists every world when it opens: it calls startSearch, not the text box, and an empty text also searches
        ('libApplication.so', 0x6218c0, 'f4f2e1ff', '6cf2e1ff'),
        ('libApplication.so', 0x61e710, '6e00009a', '00f020e3'),
    ),
    'world-credit': (
        # online worlds were paid by the day: no "LOW WORLD CREDIT!" nor "add credit" (-[World canAddWorldCredit] always says no)
        ('libApplication.so', 0x5d2ab8, '104c2de908b08de2', '0000a0e31eff2fe1'),
    ),
    'tls': (
        # HTTPS with TLS 1.2 in place of 1.0, which today's servers refuse (call to TLSv1_2_client_method)
        ('libSecurity.so', 0x40d74, '7f6a00eb', '766a00eb'),
    ),
}
FEATURES = tuple(GROUPS)


def verify():
    # Ordered (library, offset, old hex, new hex) tuples from e7ec883:build.py.
    edits = [edit for group in GROUPS.values() for edit in group]
    digest = hashlib.sha256(json.dumps(edits, separators=(',', ':')).encode()).hexdigest()
    if digest != '60ef2183f18bad5579be3d9565327005f24033ded6c154da809af5b28557a068':
        raise ValueError('Binary edits differ from the upstream baseline; review patching/binary.py')


def arm_words(module):
    """Local ARM-state instructions, written as words in disassembly order."""
    for name, source in module.arm_words:
        if not re.fullmatch(r'lib\w+\.so', name):
            raise ValueError(f'Invalid library: {name}')
        count = 0
        for number, line in enumerate(source.read_text(encoding='utf-8').splitlines(), 1):
            row = line.partition('#')[0].strip()
            if not row:
                continue
            if not re.fullmatch(r'[0-9a-f]{1,8}\s+[0-9a-f]{8}\s+[0-9a-f]{8}', row):
                raise ValueError(f'Invalid ARM word at {source}:{number}')
            at, old, new = (int(word, 16) for word in row.split())
            if at % 4:
                raise ValueError(f'Unaligned ARM word at {source}:{number}')
            count += 1
            yield name, at, old.to_bytes(4, 'little').hex(), new.to_bytes(4, 'little').hex()
        if not count:
            raise ValueError(f'Empty ARM patch: {source}')


def apply(libs: Path, enabled: set[str], modules=()):
    buffers = {}
    spans = {}
    groups = [(f, edits) for f, edits in GROUPS.items() if f in enabled]
    groups.extend((m.feature, arm_words(m)) for m in modules if m.arm_words)
    for feature, edits in groups:
        for name, at, old_hex, new_hex in edits:
            old, new = bytes.fromhex(old_hex), bytes.fromhex(new_hex)
            ranges = spans.setdefault(name, [])
            if any(at < end and start < at + len(old) for start, end in ranges):
                raise ValueError(f'{feature}: overlapping edits in {name} at {at:#x}')
            ranges.append((at, at + len(old)))
            if name not in buffers:
                buffers[name] = bytearray((libs / name).read_bytes())
            data = buffers[name]
            if len(old) != len(new) or data[at:at + len(old)] != old:
                raise ValueError(f'{feature}: unexpected bytes or replacement length in {name} at {at:#x}')
            data[at:at + len(old)] = new
    # A mismatch in any group must leave all the libraries untouched.
    for name, data in buffers.items():
        (libs / name).write_bytes(data)
