#!/usr/bin/env bash
set -euo pipefail

patcher_dir="$(cd "$(dirname "$0")" && pwd)"
repo_dir="$(dirname "$patcher_dir")"
if [[ -z "${THEOS:-}" ]]; then
    export THEOS="$HOME/.cache/unbound/theos"
fi
if [[ ! -f "$THEOS/makefiles/common.mk" ]]; then
    echo "Install Theos and the iOS 16.5 SDK, then set THEOS." >&2
    exit 1
fi

build_flags=(FINALPACKAGE=1 ARCHS=arm64)
if [[ "$(uname -s)" == Linux ]]; then
    sdk_version="${SDK_VERSION:-16.5}"
    toolchain="$THEOS/toolchain/linux/iphone/bin"
    sysroot="$THEOS/sdks/iPhoneOS${sdk_version}.sdk"
    support="$patcher_dir/.theos/support"
    mkdir -p "$support"
    "$toolchain/clang" -target arm64-apple-ios14.0 -isysroot "$sysroot" \
        -c "$patcher_dir/support/os_version_check.c" -o "$support/os_version_check.o"
    "$toolchain/ar" rcs "$support/libclang_rt.ios.a" "$support/os_version_check.o"
    build_flags+=(ADDITIONAL_CFLAGS=-Wno-unused-but-set-global
                 "ADDITIONAL_LDFLAGS=-fuse-ld=lld $support/libclang_rt.ios.a")
fi

make -C "$repo_dir" -j4 all "${build_flags[@]}"
tweak="$repo_dir/.theos/obj/Unbound.dylib"
test -s "$tweak"

mkdir -p "$patcher_dir/Resources"
cp "$tweak" "$patcher_dir/Resources/Unbound.dylib"
cp -R "$repo_dir/layout/Library/Application Support/Infinitok.bundle" "$patcher_dir/Resources/"
cp "$repo_dir/LICENSE" "$patcher_dir/Resources/Unbound-LICENSE.txt"
cp "$patcher_dir/Core/minizip/LICENSE" "$patcher_dir/Resources/MiniZip-LICENSE.txt"
cp "$repo_dir/brand/app-icon.png" "$patcher_dir/Resources/PatcherLogo.png"
for item in 120:AppIcon60x60@2x 180:AppIcon60x60@3x 152:AppIcon76x76@2x 167:AppIcon83.5x83.5@2x; do
    size="${item%%:*}"
    name="${item#*:}"
    rsvg-convert -w "$size" -h "$size" "$repo_dir/brand/app-icon.svg" -o "$patcher_dir/Resources/$name.png"
done

make -C "$patcher_dir" -j4 all "${build_flags[@]}"
app="$patcher_dir/.theos/obj/UnboundPatcher.app"
test -s "$app/UnboundPatcher"
test -s "$app/Unbound.dylib"

python3 - "$app" "$repo_dir/Unbound-Patcher.ipa" <<'PY'
import os
import pathlib
import plistlib
import sys
import tempfile
import zipfile

app = pathlib.Path(sys.argv[1])
output = pathlib.Path(sys.argv[2])
info = plistlib.loads((app / 'Info.plist').read_bytes())
assert info['CFBundleIdentifier'] == 'com.unbound.patcher'
assert info['CFBundleExecutable'] == 'UnboundPatcher'

with tempfile.NamedTemporaryFile(dir=output.parent, suffix='.ipa', delete=False) as handle:
    temp = pathlib.Path(handle.name)
try:
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
        for path in sorted(app.rglob('*')):
            if path.is_file():
                archive.write(path, 'Payload/UnboundPatcher.app/' + str(path.relative_to(app)))
    with zipfile.ZipFile(temp) as archive:
        assert archive.testzip() is None
    os.replace(temp,output)
finally:
    temp.unlink(missing_ok=True)
PY
cp "$tweak" "$repo_dir/Unbound.dylib"
printf 'Created %s and %s\n' "$repo_dir/Unbound.dylib" "$repo_dir/Unbound-Patcher.ipa"
