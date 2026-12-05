#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
cd "$ROOT"
case "$(uname -s)" in Darwin) SYSTEM=Mac;; Linux) SYSTEM=Linux;; *) echo 'Run this launcher on macOS or Linux.' >&2; exit 2;; esac
if [ "$(id -u)" = 0 ]; then echo 'Run setup as your regular user, without sudo.' >&2; exit 2; fi
case "$(uname -m)" in x86_64|amd64) ARCH=x86_64;; arm64|aarch64) ARCH=arm64;; *) echo 'Unsupported processor.' >&2; exit 2;; esac
if [ "$SYSTEM" = Linux ] && [ "$ARCH" != x86_64 ]; then echo 'This Linux release supports x86-64.' >&2; exit 2; fi
hash_file() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d ' ' -f 1; else shasum -a 256 "$1" | cut -d ' ' -f 1; fi; }
if command -v sha256sum >/dev/null 2>&1; then sha256sum -c BOOTSTRAP-SHA256SUMS; else shasum -a 256 -c BOOTSTRAP-SHA256SUMS; fi
MODE=__MODE__
PLATFORM=__PLATFORM__
if [ "$PLATFORM" != all ] && [ "$PLATFORM" != "$SYSTEM" ]; then echo 'Run this installer on its matching operating system.' >&2; exit 2; fi
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import sys; assert sys.version_info >= (3,11)' >/dev/null 2>&1; then
    if [ "$MODE" = install ]; then exec python3 -I "$ROOT/prepare.py" --platform "$PLATFORM" --install; fi
    exec python3 -I "$ROOT/prepare.py" --platform "$PLATFORM"
fi
# The existing public release is checksum-verified before reading its runtime.
# No system Python, package manager or developer tools are installed here.
__NATIVE_PINS__
command -v curl >/dev/null 2>&1 || { echo 'curl is required for HTTPS downloads.' >&2; exit 2; }
command -v tar >/dev/null 2>&1 || { echo 'tar is required for setup.' >&2; exit 2; }
mkdir -p "$ROOT/Downloads"
ARCHIVE="$ROOT/Downloads/$BASE_FILE"
if [ -f "$ARCHIVE" ]; then
    [ "$(hash_file "$ARCHIVE")" = "$BASE_SHA" ] || { echo 'Existing runtime download failed verification; move it aside and retry.' >&2; exit 2; }
else
    echo "Downloading the verified $SYSTEM shared runtime..."
    curl --fail --location --proto '=https' --proto-redir '=https' --connect-timeout 30 --max-time 3600 --retry 2 --max-filesize "$BASE_BYTES" --output "$ARCHIVE.part" "$BASE_URL"
    [ "$(hash_file "$ARCHIVE.part")" = "$BASE_SHA" ] || { echo 'Runtime archive checksum failed.' >&2; exit 2; }
    mv "$ARCHIVE.part" "$ARCHIVE"
fi
WORK=$(mktemp -d "$ROOT/.bootstrap-native.XXXXXX")
tar -xOzf "$ARCHIVE" "$BASE_ROOT/$RUNTIME_FILE" > "$WORK/python-runtime.tar.gz"
[ "$(hash_file "$WORK/python-runtime.tar.gz")" = "$RUNTIME_SHA" ] || { echo 'Python runtime checksum failed.' >&2; exit 2; }
tar -xzf "$WORK/python-runtime.tar.gz" -C "$WORK"
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV LD_LIBRARY_PATH DYLD_LIBRARY_PATH DYLD_FRAMEWORK_PATH
if [ "$SYSTEM" = Mac ]; then PYTHON="$WORK/python/bin/python3.12"; else PYTHON="$WORK/LinuxPython/bin/python3"; fi
"$PYTHON" -I -c 'import sys; assert sys.version_info >= (3,11)'
if [ "$MODE" = install ]; then exec "$PYTHON" -I "$ROOT/prepare.py" --platform "$PLATFORM" --source-cache "$ROOT/Downloads" --install; fi
exec "$PYTHON" -I "$ROOT/prepare.py" --platform "$PLATFORM" --source-cache "$ROOT/Downloads"
