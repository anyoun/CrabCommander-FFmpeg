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

# Ensure MSVC cl.exe and link.exe precede MSYS2 /usr/bin/link.exe.
CL_PATH="$(command -v cl.exe || command -v cl || true)"
if [[ -z "$CL_PATH" ]]; then
  echo "MSVC cl.exe not found on PATH. Initialize MSVC environment (vcvarsall.bat) before running." >&2
  exit 1
fi
MSVC_BIN_DIR="$(dirname "$CL_PATH")"
export PATH="${MSVC_BIN_DIR}:${PATH}"
LINK_PATH="$(command -v link.exe || command -v link || true)"
if [[ "$LINK_PATH" == "/usr/bin/link"* ]]; then
  echo "ERROR: MSYS2 ${LINK_PATH} is shadowing MSVC link.exe!" >&2
  exit 1
fi
echo "Using MSVC cl:   $(command -v cl.exe || command -v cl)"
echo "Using MSVC link: ${LINK_PATH}"

# Locate Visual Studio's bundled cmake if cmake is not already on PATH.
if ! command -v cmake >/dev/null 2>&1 && [[ -n "${VSINSTALLDIR:-}" ]]; then
  VS_CMAKE_BIN="$(cygpath -u "$VSINSTALLDIR")/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin"
  if [[ -x "${VS_CMAKE_BIN}/cmake.exe" ]]; then
    export PATH="${VS_CMAKE_BIN}:${PATH}"
  fi
fi

# Detect a working Python binary (avoid missing python3 or WindowsApps Store stub).
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1; then
  PYTHON="python3"
elif command -v python >/dev/null 2>&1 && python -c 'import sys' >/dev/null 2>&1; then
  PYTHON="python"
else
  echo "No working python3 or python found on PATH" >&2
  exit 1
fi

SRC_DIR="${WORK_DIR}/src"
DEPS_DIR="${WORK_DIR}/deps"
BUILD_DIR="${WORK_DIR}/build-${RID}"
mkdir -p "$DEPS_DIR" "$BUILD_DIR" "$OUT_DIR"

SRC_WIN="$(cygpath -m "$SRC_DIR")"
BUILD_WIN="$(cygpath -m "$BUILD_DIR")"
PREFIX_WIN="$(cygpath -m "$DEPS_DIR")"
export PKG_CONFIG_PATH="${DEPS_DIR}/lib/pkgconfig:${PKG_CONFIG_PATH:-}"

echo "=== 1. Building static zlib (/MT) (${RID}) ==="
rm -rf "${BUILD_DIR}/zlib"
cmake -S "${SRC_WIN}/zlib" -B "${BUILD_WIN}/zlib" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX_WIN" \
  -DCMAKE_POLICY_DEFAULT_CMP0091=NEW \
  -DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded \
  -DZLIB_BUILD_SHARED=OFF \
  -DZLIB_BUILD_STATIC=ON \
  -DZLIB_BUILD_TESTING=OFF \
  -DZLIB_INSTALL=ON
cmake --build "${BUILD_WIN}/zlib" --config Release
cmake --install "${BUILD_WIN}/zlib"

# Remove any accidental DLLs under deps/bin.
rm -f "${DEPS_DIR}/bin"/*.dll

# Normalize static library name so FFmpeg's MSVC check (zlib.lib / z.lib) always finds it.
ZLIB_FOUND=""
for candidate in libzs.lib libz.lib zlibstatic.lib zs.lib zlib.lib z.lib; do
  if [[ -f "${DEPS_DIR}/lib/${candidate}" ]]; then
    ZLIB_FOUND="${DEPS_DIR}/lib/${candidate}"
    break
  fi
done
if [[ -z "$ZLIB_FOUND" ]]; then
  echo "ERROR: Could not find installed static zlib library under ${DEPS_DIR}/lib" >&2
  ls -la "${DEPS_DIR}/lib" >&2
  exit 1
fi
echo "Found static zlib: ${ZLIB_FOUND}"
for target_name in zlib.lib z.lib; do
  target_path="${DEPS_DIR}/lib/${target_name}"
  if [[ "$ZLIB_FOUND" != "$target_path" ]]; then
    cp -f "$ZLIB_FOUND" "$target_path"
  fi
done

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
  # Compile dav1d with the same MSVC /MT cl.exe toolchain as zlib and FFmpeg.
  DAV1D_EXTRA+=(-Denable_asm=false)
fi
meson setup "${BUILD_WIN}/dav1d" "${SRC_WIN}/dav1d" \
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
meson compile -C "${BUILD_WIN}/dav1d"
meson install -C "${BUILD_WIN}/dav1d"

if [[ -f "${DEPS_DIR}/lib/libdav1d.a" ]] && [[ ! -f "${DEPS_DIR}/lib/dav1d.lib" ]]; then
  cp -f "${DEPS_DIR}/lib/libdav1d.a" "${DEPS_DIR}/lib/dav1d.lib"
fi

echo "Installed static deps:"
ls -la "${DEPS_DIR}/lib" "${DEPS_DIR}/lib/pkgconfig"

echo "=== 3. Building decoder-only shared FFmpeg (MSVC /MT) (${RID}) ==="
if [[ "$RID" == "win-x64" ]]; then
  FFMPEG_OS_FLAGS=(--arch=x86_64 --target-os=win64)
else
  FFMPEG_OS_FLAGS=(--arch=aarch64 --target-os=win64 --disable-asm)
  if [[ "${PROCESSOR_ARCHITECTURE:-}" != "ARM64" ]]; then
    FFMPEG_OS_FLAGS+=(--enable-cross-compile)
  fi
fi

# Use a POSIX --prefix to avoid drive-letter colons confusing MSYS2 make rules,
# while passing Windows forward-slash paths to MSVC compiler/linker flags.
FFMPEG_FLAGS=(
  --prefix="${BUILD_DIR}/ffmpeg-install"
  --toolchain=msvc
  "${FFMPEG_OS_FLAGS[@]}"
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
  if ! "${SRC_DIR}/ffmpeg/configure" "${FFMPEG_FLAGS[@]}"; then
    echo "=== FFmpeg configure failed; tail of ffbuild/config.log ===" >&2
    if [[ -f ffbuild/config.log ]]; then
      tail -n 80 ffbuild/config.log >&2
    fi
    exit 1
  fi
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

"$PYTHON" - "$RID" "$(cygpath -m "$OUT_DIR")" "${FFMPEG_FLAGS[@]}" <<'PY'
import json, sys
rid, out_dir, *flags = sys.argv[1:]
info = {"rid": rid, "configure_flags": flags}
with open(f"{out_dir}/BUILD-INFO.json", "w", encoding="utf-8") as f:
    json.dump(info, f, indent=2)
    f.write("\n")
PY

echo "=== Built ${RID} decoder-only FFmpeg ==="
ls -lh "$OUT_DIR"
