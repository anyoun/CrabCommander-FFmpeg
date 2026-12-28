#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <versions.json> <keys_dir> <work_dir>" >&2
  exit 2
fi

VERSIONS_JSON="$1"
KEYS_DIR="$2"
WORK_DIR="$3"

SOURCES_DIR="${WORK_DIR}/sources"
SRC_DIR="${WORK_DIR}/src"
mkdir -p "$SOURCES_DIR" "$SRC_DIR"

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1; then
  PYTHON="python3"
elif command -v python >/dev/null 2>&1 && python -c 'import sys' >/dev/null 2>&1; then
  PYTHON="python"
else
  echo "No working python3 or python found on PATH" >&2
  exit 1
fi

IS_WIN_PYTHON=0
if "$PYTHON" -c 'import sys; sys.exit(0 if sys.platform == "win32" else 1)'; then
  IS_WIN_PYTHON=1
fi

py_path() {
  if [[ "$IS_WIN_PYTHON" -eq 1 ]] && command -v cygpath >/dev/null 2>&1; then
    cygpath -m "$1"
  else
    printf '%s' "$1"
  fi
}

read_field() {
  "$PYTHON" - "$(py_path "$VERSIONS_JSON")" "$1" "$2" <<'PY' | tr -d '\r'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
print(data[sys.argv[2]][sys.argv[3]])
PY
}

verify_sha256() {
  local file="$1"
  local expected="$2"
  local actual
  actual=$("$PYTHON" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$(py_path "$file")" | tr -d '\r')
  if [[ "$actual" != "$expected" ]]; then
    echo "SHA-256 mismatch for ${file}: expected ${expected}, got ${actual}" >&2
    exit 1
  fi
}

download_checked() {
  local url="$1"
  local out="$2"
  local sha256="$3"
  if [[ -f "$out" ]] && [[ -n "$sha256" ]]; then
    local existing
    existing=$("$PYTHON" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$(py_path "$out")" | tr -d '\r')
    if [[ "$existing" == "$sha256" ]]; then
      echo "Using cached verified file: $(basename "$out")"
      return 0
    fi
    rm -f "$out"
  fi
  echo "Downloading ${url} ..."
  curl -4 -sSLf --retry 3 --retry-delay 2 -o "${out}.tmp" "$url"
  mv -f "${out}.tmp" "$out"
  if [[ -n "$sha256" ]]; then
    verify_sha256 "$out" "$sha256"
  fi
  echo "Verified SHA-256 for $(basename "$out"): ${sha256:-skip}"
}

FFMPEG_VER="$(read_field ffmpeg version)"
FFMPEG_URL="$(read_field ffmpeg url)"
FFMPEG_ASC_URL="$(read_field ffmpeg asc_url)"
FFMPEG_SHA256="$(read_field ffmpeg sha256)"
FFMPEG_FPR="$(read_field ffmpeg gpg_fingerprint)"

DAV1D_VER="$(read_field dav1d version)"
DAV1D_URL="$(read_field dav1d url)"
DAV1D_SHA256="$(read_field dav1d sha256)"

ZLIB_VER="$(read_field zlib version)"
ZLIB_URL="$(read_field zlib url)"
ZLIB_SHA256="$(read_field zlib sha256)"

FFMPEG_TAR="${SOURCES_DIR}/ffmpeg-${FFMPEG_VER}.tar.xz"
FFMPEG_ASC="${SOURCES_DIR}/ffmpeg-${FFMPEG_VER}.tar.xz.asc"
DAV1D_TAR="${SOURCES_DIR}/dav1d-${DAV1D_VER}.tar.xz"
ZLIB_TAR="${SOURCES_DIR}/zlib-${ZLIB_VER}.tar.xz"

download_checked "$FFMPEG_URL" "$FFMPEG_TAR" "$FFMPEG_SHA256"
download_checked "$FFMPEG_ASC_URL" "$FFMPEG_ASC" ""
download_checked "$DAV1D_URL" "$DAV1D_TAR" "$DAV1D_SHA256"
download_checked "$ZLIB_URL" "$ZLIB_TAR" "$ZLIB_SHA256"

# Verify FFmpeg GPG signature against the checked-in official release signing key.
KEY_FILE="${KEYS_DIR}/ffmpeg-release-signing.asc"
if [[ ! -f "$KEY_FILE" ]]; then
  echo "Missing GPG key file: ${KEY_FILE}" >&2
  exit 1
fi

TMP_GNUPG="$(mktemp -d)"
cleanup_gnupg() {
  GNUPGHOME="$TMP_GNUPG" gpgconf --kill all >/dev/null 2>&1 || true
  rm -rf "$TMP_GNUPG" 2>/dev/null || true
}
trap cleanup_gnupg EXIT
chmod 700 "$TMP_GNUPG"

GNUPGHOME="$TMP_GNUPG" gpg --batch --quiet --import "$KEY_FILE"
STATUS_OUT="$(GNUPGHOME="$TMP_GNUPG" gpg --batch --status-fd 1 --verify "$FFMPEG_ASC" "$FFMPEG_TAR" 2>/dev/null || true)"
if ! echo "$STATUS_OUT" | grep -q "VALIDSIG ${FFMPEG_FPR} "; then
  echo "GPG verification FAILED for ${FFMPEG_TAR} (expected fingerprint ${FFMPEG_FPR})!" >&2
  echo "$STATUS_OUT" >&2
  exit 1
fi
echo "Verified FFmpeg GPG signature: ${FFMPEG_FPR}"

extract_tar() {
  local tarfile="$1"
  local dest="$2"
  rm -rf "$dest"
  mkdir -p "$dest"
  tar -xf "$tarfile" -C "$dest" --strip-components=1
}

echo "Extracting sources into ${SRC_DIR} ..."
extract_tar "$ZLIB_TAR" "${SRC_DIR}/zlib"
extract_tar "$DAV1D_TAR" "${SRC_DIR}/dav1d"
extract_tar "$FFMPEG_TAR" "${SRC_DIR}/ffmpeg"
echo "All official upstream sources downloaded, verified, and extracted."
