from __future__ import annotations

import hashlib
import json
import os
import plistlib
import struct
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unbound_patcher import core


def _align8(value: int) -> int:
    return (value + 7) & ~7


def make_macho(signature: bool = True) -> bytes:
    """Create a minimal little-endian arm64 Mach-O executable accepted by the patcher."""
    section = bytearray(80)
    section[0:7] = b"__text\0"
    section[16:23] = b"__TEXT\0"
    struct.pack_into("<QQIIIIII", section, 32, 0x1000, 0x100, 0x1000, 2, 0, 0, 0x80000400, 0)
    segment = bytearray(72)
    struct.pack_into("<II", segment, 0, core.SEGMENT64, 72 + 80)
    segment[8:24] = b"__TEXT\0" + b"\0" * 9
    struct.pack_into("<QQQQIIII", segment, 24, 0, 0x4000, 0, 0x4000, 5, 5, 1, 0)
    commands = bytes(segment + section)
    count = 1
    if signature:
        commands += struct.pack("<IIII", core.CODE_SIGNATURE, 16, 0x3000, 0x100)
        count += 1
    header = struct.pack(
        "<IIIIIIII", 0xFEEDFACF, core.ARM64, 0, 2, count, len(commands), 0, 0
    )
    image = bytearray(0x5000)
    image[0:32] = header
    image[32:32 + len(commands)] = commands
    image[0x3000:0x3100] = b"\xab" * 0x100
    return bytes(image)


def make_encrypted_macho() -> bytes:
    command = struct.pack("<IIIIII", core.ENCRYPTION64, 24, 0x1000, 0x100, 1, 0)
    header = struct.pack("<IIIIIIII", 0xFEEDFACF, core.ARM64, 0, 2, 1, len(command), 0, 0)
    return header + command + b"\0" * 0x1000


def make_fat_macho(slice_data: bytes) -> bytes:
    offset = 0x1000
    header = struct.pack(">II", 0xCAFEBABE, 1)
    arch = struct.pack(">IIIII", core.ARM64, 0, offset, len(slice_data), 12)
    prefix = header + arch
    return prefix + b"\0" * (offset - len(prefix)) + slice_data


def make_ipa(path: Path, macho: bytes, bundle_id: str = "com.zhiliaoapp.musically") -> None:
    info = plistlib.dumps(
        {
            "CFBundleIdentifier": bundle_id,
            "CFBundleExecutable": "TikTok",
            "CFBundleDisplayName": "TikTok",
            "CFBundleShortVersionString": "48.0.0",
        },
        fmt=plistlib.FMT_BINARY,
    )
    localized = plistlib.dumps({"CFBundleDisplayName": "TikTok"}, fmt=plistlib.FMT_BINARY)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        def add(name: str, data: bytes, mode: int = 0o100644) -> None:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 2, 3, 4, 6))
            info.external_attr = mode << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)

        add("Payload/TikTok.app/Info.plist", info)
        add("Payload/TikTok.app/TikTok", macho, 0o100755)
        add("Payload/TikTok.app/_CodeSignature/CodeResources", b"old signature")
        add("Payload/TikTok.app/embedded.mobileprovision", b"old profile")
        add("Payload/TikTok.app/en.lproj/InfoPlist.strings", localized)
        add("Payload/TikTok.app/Assets.car", b"asset-data")
        add("iTunesMetadata.plist", b"metadata")


class CoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dylib = self.root / "Unbound.dylib"
        self.dylib.write_bytes(b"fake-dylib" * 16)
        self.bundle = self.root / "Infinitok.bundle"
        (self.bundle / "en.lproj").mkdir(parents=True)
        (self.bundle / "en.lproj" / "Localizable.strings").write_text('"key" = "value";\n')
        (self.bundle / "contributors.json").write_text("[]\n")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_parse_releases_filters_and_sorts(self) -> None:
        digest = "a" * 64
        note_digest = "b" * 64
        payload = [
            {
                "draft": False,
                "prerelease": False,
                "body": f"sha256 TikTok-47.9.0.ipa: {note_digest}",
                "assets": [
                    {
                        "name": "TikTok-47.9.0.ipa",
                        "size": 123,
                        "browser_download_url": "https://example.test/TikTok-47.9.0.ipa",
                    },
                    {
                        "name": "TikTok-10.0.0.ipa",
                        "size": 321,
                        "digest": f"sha256:{digest}",
                        "browser_download_url": "https://example.test/TikTok-10.0.0.ipa",
                    },
                ],
            },
            {
                "draft": True,
                "prerelease": False,
                "assets": [
                    {
                        "name": "TikTok-99.0.0.ipa",
                        "size": 1,
                        "digest": f"sha256:{digest}",
                        "browser_download_url": "https://example.test/TikTok-99.0.0.ipa",
                    }
                ],
            },
            {
                "draft": False,
                "prerelease": False,
                "assets": [
                    {
                        "name": "TikTok-48.0.0.ipa",
                        "size": 456,
                        "digest": f"sha256:{digest}",
                        "browser_download_url": "http://insecure.test/TikTok-48.0.0.ipa",
                    },
                    {
                        "name": "TikTok-48.0.0.ipa",
                        "size": 456,
                        "digest": f"sha256:{digest}",
                        "browser_download_url": "https://example.test/TikTok-48.0.0.ipa",
                    },
                ],
            },
        ]
        releases = core.parse_releases(json.dumps(payload).encode())
        self.assertEqual([r.version for r in releases], ["48.0.0", "47.9.0", "10.0.0"])
        self.assertEqual(releases[0].url, "https://example.test/TikTok-48.0.0.ipa")
        self.assertEqual(releases[1].sha256, note_digest)
        self.assertEqual(releases[2].sha256, digest)
        self.assertEqual(releases[2].size, 321)

    def test_parse_releases_rejects_bad_payload(self) -> None:
        with self.assertRaises(core.PatchError):
            core.parse_releases(b"not-json")
        with self.assertRaises(core.PatchError):
            core.parse_releases(b'{"releases": []}')

    def test_inject_dylib_thin_and_fat(self) -> None:
        original = make_macho()
        patched = core.inject_dylib(original)
        self.assertNotEqual(patched, original)
        magic, cputype, _sub, _filetype, ncmds, sizeofcmds = struct.unpack_from("<IIIIII", patched, 0)
        self.assertEqual((magic, cputype, ncmds), (0xFEEDFACF, core.ARM64, 2))
        cursor = 32
        names: list[str] = []
        for _ in range(ncmds):
            cmd, cmd_size = struct.unpack_from("<II", patched, cursor)
            if cmd in core.DYLIB_COMMANDS:
                name_offset = struct.unpack_from("<I", patched, cursor + 8)[0]
                name = patched[cursor + name_offset:cursor + cmd_size].split(b"\0")[0]
                names.append(name.decode())
            cursor += cmd_size
        self.assertEqual(cursor, 32 + sizeofcmds)
        self.assertEqual(names, ["@executable_path/Frameworks/Unbound.dylib"])
        with self.assertRaises(core.PatchError):
            core.inject_dylib(patched)

        slice_data = make_macho()
        fat = core.inject_dylib(make_fat_macho(slice_data))
        self.assertEqual(struct.unpack_from(">I", fat, 0)[0], 0xCAFEBABE)
        offset, size = struct.unpack_from(">II", fat, 16)
        injected_slice = fat[offset:offset + size]
        with self.assertRaisesRegex(core.PatchError, "уже внедрён"):
            core.inject_dylib(injected_slice)

    def test_inject_rejects_encrypted_binary(self) -> None:
        with self.assertRaisesRegex(core.PatchError, "зашифрован"):
            core.inject_dylib(make_encrypted_macho())

    def test_patch_ipa_end_to_end_and_rejects_repatch(self) -> None:
        source = self.root / "TikTok-48.0.0.ipa"
        output = self.root / "Unbound-TikTok-48.0.0.ipa"
        make_ipa(source, make_macho())
        phases: list[str] = []

        result = core.patch_ipa(
            source,
            output,
            self.dylib,
            bundle_dir=self.bundle,
            on_progress=lambda phase, _fraction: phases.append(phase),
        )
        self.assertEqual(result, output)
        self.assertIn("inspect", phases)
        self.assertIn("inject", phases)
        self.assertIn("pack", phases)
        self.assertEqual(phases[-1], "pack")

        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            names = set(archive.namelist())
            self.assertNotIn("Payload/TikTok.app/_CodeSignature/CodeResources", names)
            self.assertNotIn("Payload/TikTok.app/embedded.mobileprovision", names)
            self.assertIn("Payload/TikTok.app/Frameworks/Unbound.dylib", names)
            self.assertIn("Payload/TikTok.app/Frameworks/Infinitok.bundle/en.lproj/Localizable.strings", names)
            self.assertNotIn("Payload/TikTok.app/Frameworks/", names)

            info = plistlib.loads(archive.read("Payload/TikTok.app/Info.plist"))
            self.assertEqual(info["CFBundleDisplayName"], "Unbound")
            self.assertEqual(info["CFBundleIdentifier"], "com.zhiliaoapp.musically")
            localized = plistlib.loads(archive.read("Payload/TikTok.app/en.lproj/InfoPlist.strings"))
            self.assertEqual(localized["CFBundleDisplayName"], "Unbound")
            self.assertEqual(archive.read("Payload/TikTok.app/Assets.car"), b"asset-data")
            self.assertEqual(archive.read("iTunesMetadata.plist"), b"metadata")
            executable_info = archive.getinfo("Payload/TikTok.app/TikTok")
            self.assertEqual((executable_info.external_attr >> 16) & 0o777, 0o755)
            dylib_info = archive.getinfo("Payload/TikTok.app/Frameworks/Unbound.dylib")
            self.assertEqual((dylib_info.external_attr >> 16) & 0o777, 0o755)
            patched_executable = archive.read("Payload/TikTok.app/TikTok")
            self.assertEqual(struct.unpack_from("<I", patched_executable, 16)[0], 2)

        with zipfile.ZipFile(source) as archive:
            original_executable = archive.read("Payload/TikTok.app/TikTok")
            commands = []
            cursor = 32
            ncmds = struct.unpack_from("<I", original_executable, 16)[0]
            for _ in range(ncmds):
                cmd, cmd_size = struct.unpack_from("<II", original_executable, cursor)
                commands.append(cmd)
                cursor += cmd_size
            self.assertIn(core.CODE_SIGNATURE, commands)
            self.assertNotIn(core.LOAD_DYLIB, commands)

        again = self.root / "again.ipa"
        with self.assertRaisesRegex(core.PatchError, "Unbound"):
            core.patch_ipa(output, again, self.dylib, bundle_dir=self.bundle)
        self.assertFalse(again.exists())

    def test_patch_rejects_wrong_bundle_and_traversal(self) -> None:
        wrong = self.root / "wrong.ipa"
        make_ipa(wrong, make_macho(), bundle_id="com.example.other")
        with self.assertRaises(core.PatchError):
            core.patch_ipa(wrong, self.root / "wrong-out.ipa", self.dylib, bundle_dir=self.bundle)

        evil = self.root / "evil.ipa"
        with zipfile.ZipFile(evil, "w") as archive:
            archive.writestr("../escape", b"x")
        with self.assertRaises(core.PatchError):
            core.patch_ipa(evil, self.root / "evil-out.ipa", self.dylib, bundle_dir=self.bundle)

    def test_patch_cancel_cleans_up(self) -> None:
        source = self.root / "TikTok-48.0.0.ipa"
        output = self.root / "cancelled.ipa"
        make_ipa(source, make_macho())

        def cancel() -> bool:
            return True

        with self.assertRaises(core.PatchCancelled):
            core.patch_ipa(source, output, self.dylib, bundle_dir=self.bundle, cancel=cancel)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.glob(".unbound-*")), [])

    def test_verify_file_checks_size_and_hash(self) -> None:
        data = b"hello world" * 1000
        path = self.root / "payload.bin"
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        progress: list[float] = []
        core.verify_file(path, len(data), digest, progress.append)
        self.assertEqual(progress[-1], 1.0)
        with self.assertRaisesRegex(core.PatchError, "SHA-256"):
            core.verify_file(path, len(data), "0" * 64)
        with self.assertRaisesRegex(core.PatchError, "Размер"):
            core.verify_file(path, len(data) - 1, digest)

    def test_download_release_verifies_and_cleans_partial(self) -> None:
        data = b"ipa-bytes" * 5000
        digest = hashlib.sha256(data).hexdigest()

        class FakeResponse:
            status = 200
            headers = {"Content-Length": str(len(data))}

            def __init__(self, payload: bytes):
                self._stream = bytearray(payload)
                self._original = payload

            def geturl(self) -> str:
                return "https://example.test/TikTok-48.0.0.ipa"

            def read(self, size: int) -> bytes:
                chunk = self._stream[:size]
                del self._stream[:size]
                return bytes(chunk)

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        release = core.Release(
            "48.0.0", "TikTok-48.0.0.ipa", len(data), digest,
            "https://example.test/TikTok-48.0.0.ipa",
        )
        destination = self.root / "downloaded.ipa"
        phases: list[str] = []
        with mock.patch.object(core.urllib.request, "urlopen", return_value=FakeResponse(data)):
            core.download_release(
                release, destination,
                on_progress=lambda phase, _fraction: phases.append(phase),
            )
        self.assertEqual(destination.read_bytes(), data)
        self.assertIn("download", phases)
        self.assertIn("verify", phases)

        bad_destination = self.root / "bad.ipa"
        bad_release = core.Release(
            "48.0.0", "TikTok-48.0.0.ipa", len(data), "0" * 64,
            "https://example.test/TikTok-48.0.0.ipa",
        )
        with mock.patch.object(core.urllib.request, "urlopen", return_value=FakeResponse(data)):
            with self.assertRaisesRegex(core.PatchError, "SHA-256"):
                core.download_release(bad_release, bad_destination)
        self.assertFalse(bad_destination.exists())
        self.assertEqual(list(self.root.glob(".*.partial")), [])

        cancelled_destination = self.root / "cancelled-download.ipa"
        with mock.patch.object(core.urllib.request, "urlopen", return_value=FakeResponse(data)):
            with self.assertRaises(core.PatchCancelled):
                core.download_release(release, cancelled_destination, cancel=lambda: True)
        self.assertFalse(cancelled_destination.exists())

    def test_human_size(self) -> None:
        self.assertEqual(core.human_size(512), "512 Б")
        self.assertEqual(core.human_size(1536), "1,5 КБ")
        self.assertEqual(core.human_size(573667764), "547,1 МБ")


if __name__ == "__main__":
    unittest.main()
