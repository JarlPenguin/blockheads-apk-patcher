"""Execute the ARMv7 camera, album, completion and alert paths with mock dependencies."""
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP)


def replay(image, patched):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(0x1000, 0x1070000)
    cpu.mem_write(0x1000, image[0x1000:])
    cpu.mem_map(0x2000000, 0x100000)
    cpu.reg_write(UC_ARM_REG_C1_C0_2, 0xf00000)
    cpu.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
    world, ui, camera, game, window, send, obj, stack, end = (
        0x2000000 + i * 0x10000 for i in range(9))

    def put(address, word):
        cpu.mem_write(address, struct.pack('<I', word))

    def word(address):
        return int.from_bytes(cpu.mem_read(address, 4), 'little')

    def string(address):
        return image[address:address + 256].split(b'\0')[0].decode()

    def constant(address):
        text = string(word(address + 8))
        assert len(text) == word(address + 12)
        return text

    # The raw ELF has unrelocated selector strings. Supply the dispatch stub,
    # window geometry and the object fields used by these methods.
    put(0x105b7a0, send)
    put(0x105c4b0, window + 8)
    cpu.mem_write(window, struct.pack('<fff', 640., 480., 1.))
    put(camera + 0x14, world)
    put(world + 0xf0, ui)
    put(world + 0x98, window)
    put(world + 0xd84, game)
    nsstring, filename, message = obj + 4, obj + 8, obj + 12
    put(0xe8aaa8, nsstring)  # external NSString class relocation
    methods = {'takePhotoButtonTapped': 0x5c3e10, 'doCameraScreenshot': 0x5c3278,
               'sharePhotoFinished': 0x5c40b4, 'presentSavedToCameraRollAlert': 0x93c874}
    stubs = {0x1c2e58: 'malloc', 0x1c3fe0: 'glReadPixels', 0x264ce4: 'PNG',
             0x2560f8: 'filename', 0x1c3428: 'color', 0x1c311c: 'provider', 0x1c3434: 'image',
             0x1c2f18: 'release1', 0x1c3fbc: 'release2', 0x1c2e64: 'release3'}

    def dispatch(cpu, address, size, data):
        a, b, c, d = (cpu.reg_read(UC_ARM_REG_R0 + i) for i in range(4))
        name = stubs[address] if address in stubs else string(b)
        events.append(name)
        if name in methods:
            assert a == (game if name == 'presentSavedToCameraRollAlert' else world)
            cpu.reg_write(UC_ARM_REG_PC, methods[name])
            return
        result = obj
        if name == 'isPermissionGranted:':
            result = int(granted)
        elif name == 'filename':
            result = filename if path else 0
        elif name == 'autorelease':
            result = a
        elif name == 'PNG' and not png:
            result = 0
        elif name == 'length':
            result = length
        elif name == 'writeToFile:atomically:':
            assert c == (filename if path else 0) and d == 0
            result = written
        elif name == 'connect':
            result = 0  # The scanner has no return value to rely on.
        elif name == 'setDismissCameraUI:':
            assert a == ui and c == 1
        elif name == 'setPaused:':
            assert c == 0
        elif name == 'stringWithFormat:':
            assert a == nsstring and c == 0xf94088
            assert d == (filename if path else 0xf92a88)
            assert constant(c) == error_format
            formatted.append(constant(c).replace('%@', path if path else constant(d)))
            result = message
        elif name.startswith('initWithTitle:message:'):
            sp = cpu.reg_read(UC_ARM_REG_SP)
            assert word(sp) == game and constant(word(sp + 4)) == 'OK' and word(sp + 8) == 0
            alerts.append((constant(c), formatted[0] if d == message else constant(d)))
        cpu.reg_write(UC_ARM_REG_R0, result)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    for address in (send, 0x1c281c, *stubs):
        cpu.hook_add(UC_HOOK_CODE, dispatch, begin=address, end=address)
    success = ('Photo taken!', 'The photo has been saved to your photos.')
    error_format = 'An error occured while saving.\nPlease check there is free space available.\nFile: %@'
    photo = '/storage/emulated/0/Pictures/The Blockheads/1798675200.png'
    for granted, png, length, written, path in [
            (False, False, 0, 0, None), (True, False, 0, 0, photo),
            (True, True, 0, 0, photo), (True, True, 64, 0, photo),
            (True, True, 64, 0, '/Pictures/100% ☃/%@.png'), (True, False, 0, 0, None),
            (True, True, 64, 0, None),
            (True, True, 64, 1, photo), (True, True, 64, 0xff, photo)]:
        events, alerts, formatted = [], [], []
        put(world + 0xbfc, 1)
        cpu.reg_write(UC_ARM_REG_R0, camera)
        cpu.reg_write(UC_ARM_REG_SP, stack)
        cpu.reg_write(UC_ARM_REG_LR, end)
        cpu.emu_start(0x9d6610, end, count=5000)
        assert cpu.reg_read(UC_ARM_REG_PC) == end and cpu.reg_read(UC_ARM_REG_SP) == stack
        assert events.count('reportAchievementWithIdentifier:') == 1
        assert events.count('requestPermission:withRationaleMessage:') == int(not granted)
        assert events.count('glReadPixels') == int(granted)
        attempt = granted and png and length > 0 and (bool(path) or not patched)
        assert events.count('writeToFile:atomically:') == int(attempt)
        assert events.count('connect') == int(bool(written))
        for event in ('sharePhotoFinished', 'setDismissCameraUI:', 'sendHeartbeatData',
                      'play', 'displayCameraFlash', 'show', 'release1', 'release2', 'release3'):
            assert events.count(event) == int(granted), (event, events)
        assert events.count('setPaused:') == (2 if granted else 0)
        assert word(world + 0xbfc) == int(not granted)
        show_success = granted and (bool(written) or not patched)
        failure = ('Failed To Save Data', error_format.replace('%@', path or 'unavailable'))
        assert alerts == ([success if show_success else failure] if granted else [])
        assert events.count('stringWithFormat:') == int(granted and not show_success)
        assert 'stopAnimation' not in events and 'mainThreadFileWriteFailed:' not in events
        assert events.count('presentSavedToCameraRollAlert') == int(show_success)
