"""Core logic for the Unbound desktop patcher: catalog, download, Mach-O, IPA."""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import shutil
import struct
import tempfile
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

CATALOG_URL = "https://skytok.site/releases.json"
USER_AGENT = "UnboundDesktop/1.0"

MAX_FEED_SIZE = 8 * 1024 * 1024
MAX_ENTRY_SIZE = 2 << 30
MAX_TOTAL_SIZE = 6 << 30
MAX_HEADER = 1024 * 1024
MAX_RESOURCE_SIZE = 64 * 1024 * 1024
CHUNK = 1024 * 1024
MAX_PLIST_SIZE = 4 * 1024 * 1024

ARM64 = 0x0100000C
MACH_HEADER = 32
SEGMENT64 = 0x19
LOAD_DYLIB = 0xC
CODE_SIGNATURE = 0x1D
ENCRYPTION = 0x21
ENCRYPTION64 = 0x2C
DYLIB_COMMANDS = {0xC, 0x80000018, 0x8000001F, 0x80000023, 0x20}
DYLIB_LOAD_PATH = b"@executable_path/Frameworks/Unbound.dylib\0"
DYLIB_NAME = "Unbound.dylib"
BUNDLE_NAME = "Infinitok.bundle"
ALLOWED_BUNDLE_IDS = {"com.zhiliaoapp.musically", "com.ss.iphone.ugc.Ame"}
VERSION_RE = re.compile(r"^TikTok-([0-9]+(?:\.[0-9]+)+)\.ipa$")
SHA_LINE_RE = re.compile(r"sha256\s+TikTok-[0-9.]+\.[iI][pP][aA]\s*:\s*([0-9a-fA-F]{64})")

ProgressCallback = Callable[[str, float], None]
CancelCheck = Callable[[], bool]


class PatchError(Exception):
    """User-facing error with a short explanation."""


class PatchCancelled(Exception):
    """Raised when the user cancels an operation."""


def _noop_progress(_phase: str, _fraction: float) -> None:
    pass


def _never_cancel() -> bool:
    return False


def _fail(message: str) -> PatchError:
    return PatchError(message)


# ---------------------------------------------------------------------------
# Catalog and download
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Release:
    version: str
    file_name: str
    size: int
    sha256: str
    url: str


def _version_key(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def _is_https_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password


def _digest_from_asset(asset: dict) -> str | None:
    value = asset.get("digest")
    if not isinstance(value, str):
        return None
    value = value.lower()
    if not value.startswith("sha256:"):
        return None
    digest = value[7:]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        return None
    return digest


def parse_releases(data: bytes) -> list[Release]:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _fail("Каталог вернул некорректный ответ.") from exc
    if not isinstance(payload, list):
        raise _fail("Каталог версий имеет неожиданный формат.")

    releases: dict[str, Release] = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        if item.get("draft") is not False or item.get("prerelease") is not False:
            continue
        assets = item.get("assets")
        if not isinstance(assets, list):
            continue
        body = item.get("body") if isinstance(item.get("body"), str) else ""
        note_digest = None
        match = SHA_LINE_RE.search(body)
        if match:
            note_digest = match.group(1).lower()
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            file_name = asset.get("name")
            if not isinstance(file_name, str):
                continue
            version_match = VERSION_RE.fullmatch(file_name)
            if not version_match:
                continue
            version = version_match.group(1)
            if version in releases:
                continue
            size = asset.get("size")
            if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
                continue
            digest = _digest_from_asset(asset) or note_digest
            if not digest:
                continue
            url = asset.get("browser_download_url")
            if not isinstance(url, str) or not _is_https_url(url):
                continue
            releases[version] = Release(version, file_name, size, digest, url)

    return sorted(releases.values(), key=lambda release: _version_key(release.version), reverse=True)


def fetch_releases(url: str = CATALOG_URL, cancel: CancelCheck = _never_cancel) -> list[Release]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = getattr(response, "status", None)
            if status != 200 or not _is_https_url(response.geturl()):
                raise _fail(f"Каталог вернул неожиданный ответ (HTTP {status}).")
            data = bytearray()
            while True:
                if cancel():
                    raise PatchCancelled()
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > MAX_FEED_SIZE:
                    raise _fail("Список версий с сервера слишком большой.")
    except PatchError:
        raise
    except PatchCancelled:
        raise
    except Exception as exc:  # urllib raises several unrelated exception types
        raise _fail(f"Не удалось загрузить каталог версий: {exc}") from exc
    return parse_releases(bytes(data))


def verify_file(path: Path, size: int, sha256: str,
                on_progress: Callable[[float], None] = lambda _f: None,
                cancel: CancelCheck = _never_cancel) -> None:
    actual = hashlib.sha256()
    done = 0
    with path.open("rb") as handle:
        while True:
            if cancel():
                raise PatchCancelled()
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            actual.update(chunk)
            done += len(chunk)
            if done > size:
                raise _fail("Размер скачанного файла больше опубликованного.")
            on_progress(done / max(size, 1))
    if done != size:
        raise _fail("Размер скачанного файла не совпадает с опубликованным.")
    if actual.hexdigest() != sha256.lower():
        raise _fail("SHA-256 не совпал. Файл повреждён при загрузке — попробуйте ещё раз.")


def download_release(release: Release, destination: Path,
                     on_progress: ProgressCallback = _noop_progress,
                     cancel: CancelCheck = _never_cancel) -> Path:
    destination = Path(destination)
    if destination.exists():
        raise _fail("Файл назначения уже существует.")
    if not destination.parent.is_dir():
        raise _fail("Папка для загрузки недоступна.")
    if not _is_https_url(release.url) or release.size <= 0 or len(release.sha256) != 64:
        raise _fail("Источник не предоставил корректную HTTPS-ссылку на IPA.")

    partial = destination.with_name(f".{destination.name}.{os.getpid()}.partial")
    try:
        request = urllib.request.Request(release.url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as response:
            status = getattr(response, "status", None)
            if status != 200 or not _is_https_url(response.geturl()):
                raise _fail(f"Сервер вернул HTTP {status} при скачивании IPA.")
            expected_length = response.headers.get("Content-Length")
            if expected_length is not None and expected_length.isdigit() and int(expected_length) > release.size:
                raise _fail("Сервер отдаёт файл больше опубликованного размера.")
            done = 0
            last_reported = -1.0
            with partial.open("wb") as handle:
                while True:
                    if cancel():
                        raise PatchCancelled()
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > release.size:
                        raise _fail("Загрузка превысила опубликованный размер файла.")
                    handle.write(chunk)
                    fraction = done / release.size
                    if fraction - last_reported >= 0.001 or done == release.size:
                        last_reported = fraction
                        on_progress("download", fraction)
            if done != release.size:
                raise _fail("Загрузка прервана: размер файла не совпадает с опубликованным.")
        verify_file(partial, release.size, release.sha256,
                    lambda fraction: on_progress("verify", fraction), cancel)
        os.replace(partial, destination)
        return destination
    except PatchError:
        raise
    except PatchCancelled:
        raise
    except Exception as exc:
        raise _fail(f"Не удалось скачать IPA: {exc}") from exc
    finally:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Mach-O injection (arm64 iOS slices, thin or universal)
# ---------------------------------------------------------------------------

def _word(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _be32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def _be64(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from(">Q", data, offset)[0]


def _le64(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def _align8(value: int) -> int:
    return (value + 7) & ~7


def _edit_macho_slice(chunk: bytearray, slice_size: int) -> int:
    """Insert LC_LOAD_DYLIB into one little-endian arm64 Mach-O slice.

    Mutates ``chunk`` (the first min(slice_size, MAX_HEADER) bytes of the
    slice) and returns how many header bytes should be written back.
    """
    available = len(chunk)
    if available < MACH_HEADER or _word(chunk, 0) != 0xFEEDFACF or \
            _word(chunk, 4) != ARM64 or _word(chunk, 12) != 2:
        raise _fail("Нужен IPA только с arm64 iOS-бинарниками.")
    count = _word(chunk, 16)
    sizeofcmds = _word(chunk, 20)
    if sizeofcmds > available - MACH_HEADER or count > sizeofcmds // 8:
        raise _fail("Повреждённые load-команды Mach-O.")

    cursor = MACH_HEADER
    end = cursor + sizeofcmds
    signature = 0
    first_section = slice_size
    has_text = False

    for _ in range(count):
        if end - cursor < 8:
            raise _fail("Повреждённые load-команды Mach-O.")
        cmd = cursor
        cmd_type = _word(chunk, cmd)
        cmd_size = _word(chunk, cmd + 4)
        if cmd_size < 8 or cmd_size % 8 or cmd_size > end - cursor:
            raise _fail("Повреждённые load-команды Mach-O.")

        if cmd_type in (ENCRYPTION, ENCRYPTION64):
            if cmd_size < 24:
                raise _fail("Повреждённые load-команды Mach-O.")
            if _word(chunk, cmd + 16):
                raise _fail("Бинарник зашифрован (FairPlay). Выберите расшифрованный IPA.")
        elif cmd_type == SEGMENT64:
            if cmd_size < 72 or _word(chunk, cmd + 64) != (cmd_size - 72) // 80 or (cmd_size - 72) % 80:
                raise _fail("Повреждённые load-команды Mach-O.")
            start = _le64(chunk, cmd + 40)
            span = _le64(chunk, cmd + 48)
            if start > slice_size or span > slice_size - start:
                raise _fail("Повреждённые load-команды Mach-O.")
            if start and span and start < first_section:
                first_section = start
            segname = bytes(chunk[cmd + 8:cmd + 24])
            header_segment = start == 0 and span >= end and segname.startswith(b"__TEXT\0")
            for section in range(cmd + 72, cmd + cmd_size, 80):
                flags = _word(chunk, section + 64) & 255
                offset = _word(chunk, section + 48)
                section_size = _le64(chunk, section + 40)
                if flags in (1, 12, 18) or not section_size:
                    continue
                if offset < end or offset < start or offset > start + span or \
                        section_size > start + span - offset:
                    raise _fail("Повреждённые load-команды Mach-O.")
                if offset < first_section:
                    first_section = offset
                if header_segment:
                    has_text = True
        elif cmd_type == CODE_SIGNATURE:
            if cmd_size != 16 or signature or _word(chunk, cmd + 8) < end:
                raise _fail("Повреждённые load-команды Mach-O.")
            data_offset = _word(chunk, cmd + 8)
            data_size = _word(chunk, cmd + 12)
            if data_offset + data_size > slice_size:
                raise _fail("Повреждённые load-команды Mach-O.")
            signature = cmd
        elif cmd_type in DYLIB_COMMANDS:
            if cmd_size < 24:
                raise _fail("Повреждённые load-команды Mach-O.")
            name_offset = _word(chunk, cmd + 8)
            if name_offset < 24 or name_offset >= cmd_size:
                raise _fail("Повреждённые load-команды Mach-O.")
            name_bytes = bytes(chunk[cmd + name_offset:cmd + cmd_size])
            terminator = name_bytes.find(b"\0")
            if terminator < 0:
                raise _fail("Повреждённые load-команды Mach-O.")
            name = name_bytes[:terminator].decode("utf-8", "replace")
            base = name.rsplit("/", 1)[-1]
            if base == DYLIB_NAME:
                raise _fail("В этот IPA уже внедрён Unbound.dylib.")
        cursor += cmd_size

    if cursor != end or not has_text:
        raise _fail("Повреждённые load-команды Mach-O.")

    command_size = _align8(24 + len(DYLIB_LOAD_PATH))
    next_offset = end - (16 if signature else 0)
    new_end = next_offset + command_size
    if new_end > first_section or new_end > available:
        raise _fail("В заголовке Mach-O недостаточно места для внедрения библиотеки.")
    if any(chunk[index] != 0 for index in range(end, new_end)):
        raise _fail("Область выравнивания заголовка Mach-O содержит данные.")

    commands = bytearray(chunk[MACH_HEADER:end])
    if signature:
        local_signature = signature - MACH_HEADER
        del commands[local_signature:local_signature + 16]

    command = bytearray(command_size)
    struct.pack_into("<III", command, 0, LOAD_DYLIB, command_size, 24)
    command[24:24 + len(DYLIB_LOAD_PATH)] = DYLIB_LOAD_PATH
    commands.extend(command)

    chunk[MACH_HEADER:new_end] = commands
    struct.pack_into("<I", chunk, 16, count + (0 if signature else 1))
    struct.pack_into("<I", chunk, 20, new_end - MACH_HEADER)
    return new_end


def inject_dylib(executable: bytes) -> bytes:
    """Return a copy of an arm64 iOS Mach-O executable with Unbound linked."""
    if len(executable) < 8:
        raise _fail("Исполняемый файл приложения повреждён или слишком мал.")
    data = bytearray(executable)
    magic = int.from_bytes(data[0:4], "big")
    if magic in (0xCAFEBABE, 0xCAFEBABF):
        stride = 20 if magic == 0xCAFEBABE else 32
        count = _be32(data, 4)
        if not count or count > 16 or 8 + stride * count > len(data):
            raise _fail("Повреждённый универсальный Mach-O.")
        slices: list[tuple[int, int]] = []
        header_len = 8 + stride * count
        for index in range(count):
            arch = 8 + index * stride
            if _be32(data, arch) != ARM64:
                raise _fail("Нужен IPA только с arm64 iOS-бинарниками.")
            if stride == 20:
                start = _be32(data, arch + 8)
                size = _be32(data, arch + 12)
            else:
                start = _be64(data, arch + 8)
                size = _be64(data, arch + 16)
            if start < header_len or start > len(data) or size > len(data) - start:
                raise _fail("Повреждённый универсальный Mach-O.")
            for other_start, other_size in slices:
                if start < other_start + other_size and other_start < start + size:
                    raise _fail("Повреждённый универсальный Mach-O.")
            slices.append((start, size))
        for start, size in slices:
            window_size = min(size, MAX_HEADER)
            chunk = bytearray(data[start:start + window_size])
            written = _edit_macho_slice(chunk, size)
            data[start:start + written] = chunk[:written]
        return bytes(data)

    window_size = min(len(data), MAX_HEADER)
    chunk = bytearray(data[:window_size])
    written = _edit_macho_slice(chunk, len(data))
    data[:written] = chunk[:written]
    return bytes(data)


# ---------------------------------------------------------------------------
# IPA patching
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Resource:
    name: str
    path: Path
    size: int
    executable: bool


def _safe_path(path: str) -> bool:
    if not path or "\\" in path or ":" in path or any(ord(c) < 32 for c in path):
        return False
    if len(path.encode("utf-8")) > 2048:
        return False
    if path.endswith("/"):
        path = path[:-1]
    parts = path.split("/")
    return 0 < len(parts) <= 64 and all(part and part not in (".", "..") for part in parts)


def _entry_key(path: str) -> str:
    key = unicodedata.normalize("NFC", path).casefold()
    return key.rstrip("/")


def _make_zipinfo(name: str, date_time: tuple, mode: int, compress_type: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=date_time)
    info.compress_type = compress_type
    info.external_attr = mode << 16
    info.create_system = 3
    return info


def _collect_bundle(bundle_dir: Path | None) -> list[tuple[str, Path, int]]:
    if bundle_dir is None:
        return []
    bundle_dir = Path(bundle_dir)
    if not bundle_dir.is_dir():
        return []
    result: list[tuple[str, Path, int]] = []
    for root, dirs, files in os.walk(bundle_dir, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                raise _fail(f"Ресурс не является обычным файлом: {name}")
            rel = path.relative_to(bundle_dir).as_posix()
            if not _safe_path(rel):
                raise _fail(f"Недопустимое имя ресурса: {rel}")
            size = path.stat().st_size
            if size < 0 or size > MAX_RESOURCE_SIZE:
                raise _fail(f"Ресурс слишком большой: {rel}")
            result.append((f"{BUNDLE_NAME}/{rel}", path, size))
    return result


def _read_plist(data: bytes) -> dict:
    if not data or len(data) > MAX_PLIST_SIZE:
        raise _fail("Некорректный файл метаданных приложения.")
    try:
        value = plistlib.loads(data)
    except Exception as exc:
        raise _fail("Некорректный файл метаданных приложения.") from exc
    if not isinstance(value, dict):
        raise _fail("Некорректный файл метаданных приложения.")
    return value


def patch_ipa(input_path: Path, output_path: Path, dylib_path: Path,
              bundle_dir: Path | None = None, display_name: str = "Unbound",
              on_progress: ProgressCallback = _noop_progress,
              cancel: CancelCheck = _never_cancel) -> Path:
    """Inject Unbound.dylib into a decrypted TikTok IPA, writing a new IPA."""
    input_path = Path(input_path)
    output_path = Path(output_path)
    dylib_path = Path(dylib_path)
    if output_path.exists():
        raise _fail("Файл назначения уже существует. Выберите новое имя.")
    if not output_path.parent.is_dir():
        raise _fail("Папка для сохранения IPA недоступна.")
    if not input_path.is_file():
        raise _fail("Выбранный IPA не найден.")
    try:
        stat = os.lstat(dylib_path)
    except OSError as exc:
        raise _fail("Unbound.dylib не найден.") from exc
    if not os.path.isfile(dylib_path) or os.path.islink(dylib_path) or stat.st_size <= 0 or \
            stat.st_size > MAX_RESOURCE_SIZE:
        raise _fail("Unbound.dylib повреждён или слишком большой.")

    resources: list[Resource] = [
        Resource(f"{DYLIB_NAME}", dylib_path, stat.st_size, True)
    ]
    for name, path, size in _collect_bundle(bundle_dir):
        resources.append(Resource(name, path, size, False))

    archive_error = "IPA повреждён, не поддерживается или его не удалось записать. Проверьте свободное место."
    work_dir = Path(tempfile.mkdtemp(prefix=".unbound-", dir=output_path.parent))
    temporary = work_dir / "Unbound.ipa"
    try:
        try:
            source = zipfile.ZipFile(input_path, "r")
        except (zipfile.BadZipFile, OSError) as exc:
            raise _fail("Не удалось открыть выбранный IPA.") from exc

        with source:
            infos = source.infolist()
            if not infos or len(infos) > 120000:
                raise _fail(archive_error)
            entries: list[tuple[zipfile.ZipInfo, str, bool]] = []
            paths: set[str] = set()
            files: set[str] = set()
            app_name: str | None = None
            executable: str | None = None
            executable_info: zipfile.ZipInfo | None = None
            plist_path: str | None = None
            total_uncompressed = 0

            for index, info in enumerate(infos):
                if cancel():
                    raise PatchCancelled()
                name = info.filename
                if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise _fail("Небезопасный путь, неподдерживаемая запись ZIP или слишком большой IPA.")
                if not _safe_path(name) or info.file_size > MAX_ENTRY_SIZE:
                    raise _fail("Небезопасный путь, неподдерживаемая запись ZIP или слишком большой IPA.")
                directory = name.endswith("/")
                type_bits = (info.external_attr >> 16) & 0o170000
                if (type_bits and type_bits != (0o040000 if directory else 0o100000)) or \
                        (directory and info.file_size != 0):
                    raise _fail("Небезопасный путь, неподдерживаемая запись ZIP или слишком большой IPA.")
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_TOTAL_SIZE:
                    raise _fail("Небезопасный путь, неподдерживаемая запись ZIP или слишком большой IPA.")
                key = _entry_key(name)
                if key in paths:
                    raise _fail("В IPA найдены повторяющиеся пути.")
                paths.add(key)
                if not directory:
                    files.add(key)

                parts = name.rstrip("/").split("/")
                if len(parts) >= 2 and parts[0] == "Payload" and parts[1].endswith(".app"):
                    current_app = f"Payload/{parts[1]}"
                    if app_name and app_name != current_app:
                        raise _fail("В IPA содержится несколько приложений.")
                    app_name = current_app
                    if len(parts) == 3 and parts[2] == "Info.plist" and not directory:
                        plist_path = name
                        try:
                            plist_data = source.read(info)
                        except Exception as exc:
                            raise _fail(archive_error) from exc
                        plist = _read_plist(plist_data)
                        identifier = plist.get("CFBundleIdentifier")
                        executable_name = plist.get("CFBundleExecutable")
                        if identifier not in ALLOWED_BUNDLE_IDS or \
                                not isinstance(executable_name, str) or \
                                not _safe_path(executable_name) or "/" in executable_name:
                            raise _fail("Выберите оригинальный расшифрованный IPA TikTok с корректным Info.plist.")
                        executable = f"{current_app}/{executable_name}"
                        plist_path = name
                entries.append((info, key, directory))
                if index % 256 == 0:
                    on_progress("inspect", (index + 1) / len(infos))

            if not executable or executable.casefold() not in files:
                raise _fail("В IPA не найден исполняемый файл TikTok.")
            on_progress("inspect", 1.0)

            app_dir = app_name
            assert app_dir is not None
            frameworks_dir = f"{app_dir}/Frameworks"
            framework_key = frameworks_dir.casefold()
            dylib_dest = f"{frameworks_dir}/{DYLIB_NAME}"
            bundle_dest = f"{frameworks_dir}/{BUNDLE_NAME}"
            if framework_key in files or dylib_dest.casefold() in paths or \
                    bundle_dest.casefold() in paths:
                raise _fail("В IPA уже есть Unbound или несовместимая папка Frameworks.")
            dylib_prefix = dylib_dest.casefold() + "/"
            bundle_prefix = bundle_dest.casefold() + "/"
            for key in paths:
                if key.startswith(dylib_prefix) or key.startswith(bundle_prefix):
                    raise _fail("В IPA уже есть ресурсы Unbound.")
                parent = key.rsplit("/", 1)[0] if "/" in key else ""
                while parent:
                    if parent in files:
                        raise _fail("В IPA найдены конфликтующие пути.")
                    parent = parent.rsplit("/", 1)[0] if "/" in parent else ""

            for info, key, _directory in entries:
                if key == executable.casefold():
                    executable_info = info
                    break
            if executable_info is None:
                raise _fail("В IPA не найден исполняемый файл TikTok.")

            # 1. Patch the main executable in memory before writing the archive.
            on_progress("inject", 0.0)
            try:
                original_executable = source.read(executable_info)
            except Exception as exc:
                raise _fail(archive_error) from exc
            if len(original_executable) != executable_info.file_size:
                raise _fail(archive_error)
            on_progress("inject", 0.35)
            if cancel():
                raise PatchCancelled()
            patched_executable = inject_dylib(original_executable)
            on_progress("inject", 0.85)
            if cancel():
                raise PatchCancelled()

            signature_prefix = f"{app_dir}/_CodeSignature/"
            signature_dir = f"{app_dir}/_CodeSignature"
            profile_path = f"{app_dir}/embedded.mobileprovision"
            app_plist = f"{app_dir}/Info.plist"

            # Work out the pack total for honest progress reporting.
            def is_skipped(info: zipfile.ZipInfo) -> bool:
                name = info.filename
                return name == profile_path or name == signature_dir or name.startswith(signature_prefix)

            pack_total = sum(info.file_size for info, _key, _dir in entries if not is_skipped(info))
            pack_total = pack_total - executable_info.file_size + len(patched_executable)
            pack_total += sum(resource.size for resource in resources)
            pack_total = max(pack_total, 1)
            pack_done = 0
            last_pack = -1.0

            def report_pack(amount: int) -> None:
                nonlocal pack_done, last_pack
                pack_done += amount
                fraction = min(pack_done / pack_total, 1.0)
                if fraction - last_pack >= 0.001 or fraction >= 1.0:
                    last_pack = fraction
                    on_progress("pack", fraction)

            def read_stream(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> Iterable[bytes]:
                try:
                    with zf.open(info, "r") as stream:
                        while True:
                            if cancel():
                                raise PatchCancelled()
                            chunk = stream.read(CHUNK)
                            if not chunk:
                                break
                            yield chunk
                except PatchCancelled:
                    raise
                except Exception as exc:
                    raise _fail(archive_error) from exc

            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                                 allowZip64=True, compresslevel=6) as target:
                for info, key, directory in entries:
                    if cancel():
                        raise PatchCancelled()
                    name = info.filename
                    if is_skipped(info):
                        continue
                    date_time = info.date_time if info.date_time and info.date_time[0] >= 1980 else (2020, 1, 1, 0, 0, 0)
                    mode = (0o040000 | 0o755) if directory else \
                        (0o100000 | (0o755 if ((info.external_attr >> 16) & 0o111) else 0o644))
                    compress = zipfile.ZIP_STORED if directory else info.compress_type
                    out_info = _make_zipinfo(name, date_time, mode, compress)

                    if directory:
                        target.writestr(out_info, b"")
                        continue

                    localized = name.rsplit("/", 1)[-1] == "InfoPlist.strings" and \
                        "/" in name and name.rsplit("/", 2)[-2].endswith(".lproj") and \
                        name.rsplit("/", 2)[0] == app_dir
                    if name == app_plist or localized:
                        try:
                            metadata = _read_plist(source.read(info))
                        except Exception as exc:
                            raise _fail(archive_error) from exc
                        metadata["CFBundleDisplayName"] = display_name
                        binary = plistlib.dumps(metadata, fmt=plistlib.FMT_BINARY, sort_keys=False)
                        target.writestr(out_info, binary)
                        report_pack(len(binary))
                        continue

                    if key == executable.casefold():
                        with target.open(out_info, "w", force_zip64=True) as dst:
                            dst.write(patched_executable)
                        report_pack(len(patched_executable))
                        continue

                    with target.open(out_info, "w", force_zip64=True) as dst:
                        for chunk in read_stream(source, info):
                            dst.write(chunk)
                            report_pack(len(chunk))

                for resource in resources:
                    if cancel():
                        raise PatchCancelled()
                    out_info = _make_zipinfo(f"{app_dir}/Frameworks/{resource.name}",
                                             (1980, 1, 1, 0, 0, 0),
                                             0o100000 | (0o755 if resource.executable else 0o644),
                                             zipfile.ZIP_DEFLATED)
                    with target.open(out_info, "w", force_zip64=True) as dst, \
                            resource.path.open("rb") as src:
                        written = 0
                        while True:
                            if cancel():
                                raise PatchCancelled()
                            chunk = src.read(CHUNK)
                            if not chunk:
                                break
                            dst.write(chunk)
                            written += len(chunk)
                            report_pack(len(chunk))
                    if written != resource.size:
                        raise _fail("Ресурс изменился во время сборки.")

        on_progress("pack", 1.0)
        if cancel():
            raise PatchCancelled()
        if output_path.exists():
            raise _fail("Файл назначения уже существует. Выберите новое имя.")
        os.replace(temporary, output_path)
        return output_path
    except PatchCancelled:
        raise
    except PatchError:
        raise
    except Exception as exc:
        raise _fail(archive_error) from exc
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Locating bundled resources
# ---------------------------------------------------------------------------

def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    module = Path(__file__).resolve()
    repo_root = module.parent.parent.parent
    roots.extend([module.parent / "resources", module.parent.parent / "resources",
                  repo_root, repo_root / "patcher" / "Resources", repo_root / "packages"])
    executable_dir = Path(os.path.abspath(os.sys.argv[0])).parent
    roots.append(executable_dir)
    roots.append(executable_dir / "resources")
    roots.append(executable_dir.parent / "resources")
    meipass = getattr(os.sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
        roots.append(Path(meipass) / "resources")
    return roots


def find_default_resources() -> tuple[Path | None, Path | None]:
    env_dylib = os.environ.get("UNBOUND_DYLIB")
    dylib: Path | None = None
    if env_dylib and Path(env_dylib).is_file():
        dylib = Path(env_dylib)
    if dylib is None:
        for root in _candidate_roots():
            candidate = root / DYLIB_NAME
            if candidate.is_file():
                dylib = candidate
                break
    bundle: Path | None = None
    if dylib is not None:
        for candidate in (dylib.parent / BUNDLE_NAME,
                          dylib.parent / "Library" / "Application Support" / BUNDLE_NAME):
            if candidate.is_dir():
                bundle = candidate
                break
    if bundle is None:
        for root in _candidate_roots():
            for candidate in (root / BUNDLE_NAME,
                              root / "Library" / "Application Support" / BUNDLE_NAME,
                              root / "layout" / "Library" / "Application Support" / BUNDLE_NAME,
                              root.parent / "layout" / "Library" / "Application Support" / BUNDLE_NAME,
                              root / "patcher" / "Resources" / BUNDLE_NAME):
                if candidate.is_dir():
                    bundle = candidate
                    break
            if bundle is not None:
                break
    return dylib, bundle


def find_bundle_for_dylib(dylib: Path) -> Path | None:
    for candidate in (dylib.parent / BUNDLE_NAME,
                      dylib.parent / "Library" / "Application Support" / BUNDLE_NAME):
        if candidate.is_dir():
            return candidate
    for root in _candidate_roots():
        candidate = root / "layout" / "Library" / "Application Support" / BUNDLE_NAME
        if candidate.is_dir():
            return candidate
    _, bundle = find_default_resources()
    return bundle


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            if unit == "Б":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}".replace(".", ",")
        value /= 1024
    return f"{size} Б"
