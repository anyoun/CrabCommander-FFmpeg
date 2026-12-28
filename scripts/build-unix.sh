#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <rid: linux-x64|linux-arm64|osx-arm64> <work_dir> <out_dir>" >&2
  exit 2
fi

RID="$1"
WORK_DIR="$2"
OUT_DIR="$3"

SRC_DIR="${WORK_DIR}/src"
DEPS_DIR="${WORK_DIR}/deps"
BUILD_DIR="${WORK_DIR}/build-${RID}"
mkdir -p "$DEPS_DIR" "$BUILD_DIR" "$OUT_DIR"

export PKG_CONFIG_PATH="${DEPS_DIR}/lib/pkgconfig:${PKG_CONFIG_PATH:-}"

case "$RID" in
  linux-x64|linux-arm64)
    OS_KIND="linux"
    NPROC="$(nproc)"
    EXTRA_CFLAGS="-I${DEPS_DIR}/include -O2"
    # DT_RUNPATH '$ORIGIN' is stamped cleanly via patchelf after copying (avoids make/sh $$ escaping).
    EXTRA_LDFLAGS="-L${DEPS_DIR}/lib -Wl,--exclude-libs,ALL"
    FFMPEG_OS_FLAGS=()
    ;;
  osx-arm64)
    OS_KIND="macos"
    NPROC="$(sysctl -n hw.ncpu)"
    export MACOSX_DEPLOYMENT_TARGET="11.0"
    EXTRA_CFLAGS="-I${DEPS_DIR}/include -O2 -mmacosx-version-min=11.0"
    EXTRA_LDFLAGS="-L${DEPS_DIR}/lib -mmacosx-version-min=11.0 -Wl,-rpath,@loader_path"
    FFMPEG_OS_FLAGS=(--install-name-dir="@rpath")
    ;;
  *)
    echo "Unsupported Unix RID: ${RID}" >&2
    exit 2
    ;;
esac

echo "=== 1. Building static zlib (${RID}) ==="
rm -rf "${BUILD_DIR}/zlib"
cp -a "${SRC_DIR}/zlib" "${BUILD_DIR}/zlib"
(
  cd "${BUILD_DIR}/zlib"
  CFLAGS="-O2 -fPIC $([[ "$OS_KIND" == "macos" ]] && echo "-mmacosx-version-min=11.0" || true)" \
    ./configure --prefix="$DEPS_DIR" --static
  make -j"$NPROC"
  make install
)

echo "=== 2. Building static dav1d (${RID}) ==="
rm -rf "${BUILD_DIR}/dav1d"
meson setup "${BUILD_DIR}/dav1d" "${SRC_DIR}/dav1d" \
  --prefix="$DEPS_DIR" \
  --libdir=lib \
  --default-library=static \
  --buildtype=release \
  -Denable_tools=false \
  -Denable_tests=false \
  -Denable_examples=false \
  -Denable_docs=false \
  -Dc_args="-O2 -fPIC $([[ "$OS_KIND" == "macos" ]] && echo "-mmacosx-version-min=11.0" || true)"
meson compile -C "${BUILD_DIR}/dav1d" -j"$NPROC"
meson install -C "${BUILD_DIR}/dav1d"

echo "=== 3. Building decoder-only shared FFmpeg (${RID}) ==="
FFMPEG_FLAGS=(
  --prefix="${BUILD_DIR}/ffmpeg-install"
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
  --enable-pthreads
  --enable-pic
  --enable-zlib
  --enable-libdav1d
  --enable-swresample
  --enable-swscale
  --extra-cflags="$EXTRA_CFLAGS"
  --extra-ldflags="$EXTRA_LDFLAGS"
  "${FFMPEG_OS_FLAGS[@]}"
)

rm -rf "${BUILD_DIR}/ffmpeg" "${BUILD_DIR}/ffmpeg-install"
mkdir -p "${BUILD_DIR}/ffmpeg"
(
  cd "${BUILD_DIR}/ffmpeg"
  "${SRC_DIR}/ffmpeg/configure" "${FFMPEG_FLAGS[@]}"
  make -j"$NPROC"
  make install
)

echo "=== 4. Copying canonical 5 core shared libraries into ${OUT_DIR} ==="
rm -f "${OUT_DIR}"/*.so* "${OUT_DIR}"/*.dylib "${OUT_DIR}/BUILD-INFO.json"

if [[ "$OS_KIND" == "linux" ]]; then
  for pair in "libavutil:61" "libavcodec:63" "libavformat:63" "libswresample:7" "libswscale:10"; do
    base="${pair%%:*}"
    abi="${pair##*:}"
    src="${BUILD_DIR}/ffmpeg-install/lib/${base}.so.${abi}"
    if [[ ! -e "$src" ]]; then
      echo "Missing expected library: ${src}" >&2
      ls -la "${BUILD_DIR}/ffmpeg-install/lib/" >&2
      exit 1
    fi
    cp -L "$src" "${OUT_DIR}/${base}.so.${abi}"
    strip --strip-unneeded "${OUT_DIR}/${base}.so.${abi}" 2>/dev/null || true
    if [[ "$base" != "libavutil" ]]; then
      patchelf --set-rpath '$ORIGIN' "${OUT_DIR}/${base}.so.${abi}"
    fi
  done
else
  for pair in "libavutil:61" "libavcodec:63" "libavformat:63" "libswresample:7" "libswscale:10"; do
    base="${pair%%:*}"
    abi="${pair##*:}"
    src="${BUILD_DIR}/ffmpeg-install/lib/${base}.${abi}.dylib"
    if [[ ! -e "$src" ]]; then
      echo "Missing expected library: ${src}" >&2
      ls -la "${BUILD_DIR}/ffmpeg-install/lib/" >&2
      exit 1
    fi
    cp -L "$src" "${OUT_DIR}/${base}.${abi}.dylib"
    # Ensure @rpath id and @loader_path rpath on every dylib.
    install_name_tool -id "@rpath/${base}.${abi}.dylib" "${OUT_DIR}/${base}.${abi}.dylib"
    if ! otool -l "${OUT_DIR}/${base}.${abi}.dylib" | grep -A 2 "cmd LC_RPATH" | grep -q "@loader_path"; then
      install_name_tool -add_rpath "@loader_path" "${OUT_DIR}/${base}.${abi}.dylib"
    fi
  done
fi

# Record exact configure flags for FFmpeg-THIRD-PARTY-NOTICES.txt
python3 - "$RID" "$OUT_DIR" "${FFMPEG_FLAGS[@]}" <<'PY'
import json, sys
rid, out_dir, *flags = sys.argv[1:]
info = {"rid": rid, "configure_flags": flags}
with open(f"{out_dir}/BUILD-INFO.json", "w", encoding="utf-8") as f:
    json.dump(info, f, indent=2)
    f.write("\n")
PY

echo "=== Built ${RID} decoder-only FFmpeg ==="
ls -lh "$OUT_DIR"
