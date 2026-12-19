"""Run python3 Tests/test_core.py from Core on a host with clang and zlib."""
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

ARM64 = 0x0100000C
NAME = 'Payload/Sample.app/Sample'
LIB = b'@executable_path/Frameworks/Unbound.dylib\0'


def thin(cryptid=0, offset=4096, signed=False):
    data = bytearray(8192)
    struct.pack_into('<8I', data, 0, 0xfeedfacf, ARM64, 0, 2, 2 + signed, 176 + 16 * signed, 0, 0)
    struct.pack_into('<II16sQQQQIIII', data, 32, 25, 152, b'__TEXT', 0, 8192, 0, 8192, 5, 5, 1, 0)
    struct.pack_into('<16s16sQQI', data, 104, b'__text', b'__TEXT', offset, 64, offset)
    struct.pack_into('<6I', data, 184, 44, 24, 0, 0, cryptid, 0)
    if signed:
        struct.pack_into('<4I', data, 208, 29, 16, 8000, 192)
    data[offset:offset+4] = b'CODE'
    return data


def fat(wide, encrypted):
    data = bytearray(4096)
    struct.pack_into('>II', data, 0, 0xcafebabe + wide, 2)
    for index in range(2):
        fmt = '>IIQQII' if wide else '>IIIII'
        values = [ARM64, index * 2, len(data), 8192, 12] + ([0] if wide else [])
        struct.pack_into(fmt, data, 8 + struct.calcsize(fmt)*index, *values)
        data.extend(thin(index * encrypted))
    return data


def check(payload, reason=None, count=1, corrupt=False):
    with zipfile.ZipFile(source, 'w', compression=zipfile.ZIP_STORED if corrupt else zipfile.ZIP_DEFLATED) as z:
        z.writestr(NAME, payload)
    if corrupt:
        source.write_bytes(source.read_bytes().replace(b'CODE', b'FAIL'))
    original = source.read_bytes()
    result = subprocess.run([runner, source, NAME, output], capture_output=True)
    assert source.read_bytes() == original
    assert result.returncode == (1 if reason else 0), result.stderr
    if reason:
        assert reason.encode() in result.stderr, result.stderr
        assert not output.exists()
        return
    with zipfile.ZipFile(output) as z:
        assert not z.testzip() and z.getinfo(NAME).external_attr >> 16 == 0o100755
        patched = z.read(NAME)
        assert len(patched) == len(payload) and patched.count(LIB) == count
        for start in ([0] if count == 1 else [4096, 12288]):
            assert struct.unpack_from('<II', patched, start+16) == (3, 248)
            assert struct.unpack_from('<III', patched, start+208) == (12, 72, 24)
            assert patched[start+280:start+8192] == payload[start+280:start+8192]
    output.unlink()
    return patched


with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    runner, source, output = root/'fixture', root/'source.ipa', root/'patched.ipa'
    subprocess.run(['clang', '-g', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-DNOCRYPT', '-DNOUNCRYPT', '-I.', 'Tests/fixture.c', 'UBMachO.c', 'UBZip.c',
                    *Path('minizip').glob('*.c'), '-lz', '-o', runner], check=True)
    check(check(thin()), 'already linked')
    check(thin(signed=True))
    check(thin(cryptid=1), 'encrypted')
    check(thin(offset=216), 'padding')
    check(thin(), 'CRC', corrupt=True)
    check(thin()[:150], 'Invalid')
    for wide in (False, True):
        check(fat(wide, False), count=2)
        check(fat(wide, True), 'encrypted')
    print('Core ZIP and Mach-O fixtures passed')
