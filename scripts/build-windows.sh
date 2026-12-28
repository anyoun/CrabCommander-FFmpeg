#!/usr/bin/env bash
set -euo pipefail

# Run inside MSYS2 bash with MSVC vcvarsall.bat already loaded (via ilammy/msvc-dev-cmd).
if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <rid: win-x64|win-arm64> <work_dir> <out_dir>" >&2
  exit 2
fi

RID="$1"
WORK_DIR="$2"
OUT_DIR="$3"

case "$RID" in
  win-x64|win-arm64) ;;
  *) echo "Unsupported Windows RID: ${RID}" >&2; exit 2 ;;
esac

SRC_DIR="${WORK_DIR}/src"
DEPS_DIR="${WORK_DIR}/deps"
BUILD_DIR="${WORK_DIR}/build-${RID}"
mkdir -p "$DEPS_DIR" "$BUILD_DIR" "$OUT_DIR"

PREFIX_WIN="$(cygpath -m "$DEPS_DIR")"
export PKG_CONFIG_PATH="${DEPS_DIR}/lib/pkgconfig:${PKG_CONFIG_PATH:-}"

echo "=== 1. Building static zlib (/MT) (${RID}) ==="
rm -rf "${BUILD_DIR}/zlib"
cmake -S "${SRC_DIR}/zlib" -B "${BUILD_DIR}/zlib" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX_WIN" \
  -DCMAKE_POLICY_DEFAULT_CMP0091=NEW \
  -DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded \
  -DZLIB_BUILD_TESTING=OFF \
  -DZLIB_BUILD_EXAMPLES=OFF
cmake --build "${BUILD_DIR}/zlib" --config Release
cmake --install "${BUILD_DIR}/zlib"

# Normalize static library name so FFmpeg's MSVC check (zlib.lib / z.lib) always finds it.
if [[ -f "${DEPS_DIR}/lib/zlibstatic.lib" ]] && [[ ! -f "${DEPS_DIR}/lib/zlib.lib" ]]; then
  cp "${DEPS_DIR}/lib/zlibstatic.lib" "${DEPS_DIR}/lib/zlib.lib"
fi
if [[ -f "${DEPS_DIR}/lib/zs.lib" ]] && [[ ! -f "${DEPS_DIR}/lib/zlib.lib" ]]; then
  cp "${DEPS_DIR}/lib/zs.lib" "${DEPS_DIR}/lib/zlib.lib"
fi
if [[ -f "${DEPS_DIR}/lib/zlib.lib" ]] && [[ ! -f "${DEPS_DIR}/lib/z.lib" ]]; then
  cp "${DEPS_DIR}/lib/zlib.lib" "${DEPS_DIR}/lib/z.lib"
fi

# Ensure pkg-config reports static zlib correctly.
mkdir -p "${DEPS_DIR}/lib/pkgconfig"
if [[ ! -f "${DEPS_DIR}/lib/pkgconfig/zlib.pc" ]]; then
  cat > "${DEPS_DIR}/lib/pkgconfig/zlib.pc" <<EOF
prefix=${PREFIX_WIN}
exec_prefix=\${prefix}
libdir=\${exec_prefix}/lib
includedir=\${prefix}/include

Name: zlib
Description: zlib compression library
Version: 1.4
Libs: -L\${libdir} -lzlib
Cflags: -I\${includedir}
EOF
fi

echo "=== 2. Building static dav1d (/MT) (${RID}) ==="
rm -rf "${BUILD_DIR}/dav1d"
DAV1D_EXTRA=()
if [[ "$RID" == "win-arm64" ]]; then
  if command -v clang-cl >/dev/null 2>&1; then
    export CC=clang-cl
  else
    DAV1D_EXTRA+=(-Denable_asm=false)
  fi
fi
meson setup "${BUILD_DIR}/dav1d" "$(cygpath -m "${SRC_DIR}/dav1d")" \
  --prefix="$PREFIX_WIN" \
  --libdir=lib \
  --default-library=static \
  --buildtype=release \
  -Db_vscrt=mt \
  -Denable_tools=false \
  -Denable_tests=false \
  -Denable_examples=false \
  -Denable_docs=false \
  "${DAV1D_EXTRA[@]}"
meson compile -C "${BUILD_DIR}/dav1d"
meson install -C "${BUILD_DIR}/dav1d"

echo "=== 3. Building decoder-only shared FFmpeg (MSVC /MT) (${RID}) ==="
# Prevent MSYS2's /usr/bin/link.exe from shadowing MSVC's link.exe.
if [[ -x "/c/Program Files/Microsoft Visual Studio" ]]; then true; fi
FFMPEG_FLAGS=(
  --prefix="$(cygpath -m "${BUILD_DIR}/ffmpeg-install")"
  --toolchain=msvc
  --pkg-config-flags="--static"
  --enable-shared
  --disable-static
  --disable-gpl
  --disable-nonfree
  --disable-doc
  --disable-debug
  --disable-programs
  --disable-autodetect
  --disable-encoders
  --disable-muxers
  --disable-filters
  --disable-avfilter
  --disable-devices
  --disable-avdevice
  --disable-network
  --disable-protocols
  --enable-zlib
  --enable-libdav1d
  --enable-swresample
  --enable-swscale
  --extra-cflags="-MT -I${PREFIX_WIN}/include"
  --extra-ldflags="-LIBPATH:${PREFIX_WIN}/lib"
)

rm -rf "${BUILD_DIR}/ffmpeg" "${BUILD_DIR}/ffmpeg-install"
mkdir -p "${BUILD_DIR}/ffmpeg"
(
  cd "${BUILD_DIR}/ffmpeg"
  "${SRC_DIR}/ffmpeg/configure" "${FFMPEG_FLAGS[@]}"
  make -j"$(nproc)"
  make install
)

echo "=== 4. Copying canonical 5 core DLLs into ${OUT_DIR} ==="
rm -f "${OUT_DIR}"/*.dll "${OUT_DIR}/BUILD-INFO.json"

for pair in "avutil:61" "avcodec:63" "avformat:63" "swresample:7" "swscale:10"; do
  base="${pair%%:*}"
  abi="${pair##*:}"
  src="${BUILD_DIR}/ffmpeg-install/bin/${base}-${abi}.dll"
  if [[ ! -f "$src" ]]; then
    echo "Missing expected DLL: ${src}" >&2
    ls -la "${BUILD_DIR}/ffmpeg-install/bin/" >&2
    exit 1
  fi
  cp "$src" "${OUT_DIR}/${base}-${abi}.dll"
done

python3 - "$RID" "$(cygpath -m "$OUT_DIR")" "${FFMPEG_FLAGS[@]}" <<'PY'
import json, sys
rid, out_dir, *flags = sys.argv[1:]
info = {"rid": rid, "configure_flags": flags}
with open(f"{out_dir}/BUILD-INFO.json", "w", encoding="utf-8") as f:
    json.dump(info, f, indent=2)
    f.write("\n")
PY

echo "=== Built ${RID} decoder-only FFmpeg ==="
ls -lh "$OUT_DIR"
