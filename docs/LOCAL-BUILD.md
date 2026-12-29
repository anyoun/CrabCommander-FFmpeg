# Local Builds & Testing

This document covers building, smoke-testing, packaging, and verifying `CrabCommander-FFmpeg` locally without GitHub Actions.

## Local Linux Build (Podman or Docker)

The Linux release builds run inside `manylinux_2_28` containers so the resulting shared libraries stay compatible with `glibc >= 2.28` hosts:

- `linux-x64`: `quay.io/pypa/manylinux_2_28_x86_64` (install `nasm`)
- `linux-arm64`: `quay.io/pypa/manylinux_2_28_aarch64` (no `nasm` needed)

To build `linux-x64` locally and write the generated `.nupkg` to `./dist` on the host (replace `podman` with `docker` if preferred):

```bash
mkdir -p dist out
podman run --rm \
  -v "$PWD":/repo:ro \
  -v "$PWD/out":/out \
  -v "$PWD/dist":/dist \
  -w /tmp \
  quay.io/pypa/manylinux_2_28_x86_64 bash -lc '
    set -euo pipefail
    dnf install -y gnupg2 xz pkgconf-pkg-config gcc make curl python3 patchelf nasm
    PY_BIN="$(command -v /opt/python/cp312-cp312/bin/python3 || command -v python3)"
    "$PY_BIN" -m pip install --no-cache-dir meson ninja
    export PATH="$(dirname "$PY_BIN"):$PATH"

    /repo/scripts/fetch-and-verify.sh /repo/versions.json /repo/keys /tmp/work
    /repo/scripts/build-unix.sh linux-x64 /tmp/work /out
    python3 /repo/scripts/smoke-test.py linux-x64 /out /repo/test-samples /repo/versions.json
    python3 /repo/scripts/pack-nupkg.py linux-x64 /out /repo/versions.json /dist
  '
```

For `linux-arm64` on an ARM64 host, swap the image to `quay.io/pypa/manylinux_2_28_aarch64`, drop `nasm` from `dnf install`, and pass `linux-arm64` instead of `linux-x64`.

> **Note:** `manylinux_2_28`'s system `python3` is Python 3.6, so the snippet above prefers `/opt/python/cp312-cp312/bin/python3` for installing `meson` and `ninja` (matching `.github/workflows/build.yml`). `patchelf` is required so `scripts/build-unix.sh` can stamp `DT_RUNPATH: '$ORIGIN'` onto the shared libraries.

## Local macOS Build (`osx-arm64`)

On Apple Silicon macOS with Xcode Command Line Tools and Homebrew:

```bash
brew install meson ninja pkg-config gnupg
./scripts/fetch-and-verify.sh versions.json keys work
./scripts/build-unix.sh osx-arm64 work out
python3 scripts/smoke-test.py osx-arm64 out test-samples versions.json
python3 scripts/pack-nupkg.py osx-arm64 out versions.json dist
```

## Local Windows Build (`win-x64` / `win-arm64`)

1. Open a **Developer Command Prompt for VS** targeting `x64` (for `win-x64`) or `arm64` / `amd64_arm64` (for `win-arm64`) so MSVC `cl.exe` and `link.exe` are on `PATH`.
2. Ensure native Windows Python 3.12+ (matching your target architecture) has `meson` and `ninja` installed:
   ```powershell
   python -m pip install --no-cache-dir meson ninja
   ```
3. In **MSYS2 bash** with the MSVC environment inherited (`MSYSTEM=MSYS`, `MSYS2_PATH_TYPE=inherit`) and packages `make diffutils pkgconf gnupg curl xz tar` installed (plus `nasm` for `win-x64`), fetch sources and build the shared libraries:
   ```bash
   RID=win-x64  # or win-arm64
   ./scripts/fetch-and-verify.sh versions.json keys work
   ./scripts/build-windows.sh "$RID" work out
   ```
4. Back in native Windows PowerShell or CMD (with native Python matching `$RID`), smoke-test and pack the `.nupkg`:
   ```powershell
   $rid = "win-x64"  # or "win-arm64" on an ARM64 machine
   python scripts/smoke-test.py $rid out test-samples versions.json
   python scripts/pack-nupkg.py $rid out versions.json dist
   ```

## What `scripts/smoke-test.py` Verifies

- Exact set of 5 canonical shared libraries (no extra files or CLI binaries).
- Native dependency hygiene:
  - **Linux:** `ldd` resolves only sibling and allowed system libraries, `$ORIGIN` rpath is set, max `GLIBC <= 2.28`.
  - **macOS:** `otool -L` resolves only `@rpath/`, `/usr/lib/`, or `/System/Library/Frameworks/`, with `@loader_path` rpath.
  - **Windows:** PE import table contains no forbidden CRT/MinGW runtime DLLs (`vcruntime*`, `msvcp*`, `libgcc*`, `libstdc++*`, `libwinpthread*`, `cygwin*`, `msys*`).
- Major ABI versions match `versions.json` (`avutil 61`, `avcodec 63`, `avformat 63`, `swresample 7`, `swscale 10`).
- Required decoders are present (`h264`, `hevc`, `vp9`, `libdav1d`, `png`, `mjpeg`, `aac`, `opus`).
- Encoders are absent (`libx264`, `libx265`, `h264`, `mpeg4`, `aac`).
- Every video sample in `test-samples/` opens and demuxes cleanly via an in-memory custom `AVIOContext` (confirming `--disable-protocols` works as intended).

## Testing Locally Built Libraries with CrabCommander

To test newly built libraries directly against CrabCommander's previewer test suite without packing or restoring a NuGet package:

```bash
CRABCOMMANDER_FFMPEG_DIR="<path-to-built-libs>" \
CRABCOMMANDER_FFMPEG_BUNDLED_ONLY=1 \
  dotnet test Tests/Tests.csproj --filter "FullyQualifiedName~PreviewerPdfAndVideoTests"
```

## Testing NuGet Packaging Locally (Fast Offline Check)

Validate `.nupkg` generation, required NuGet.org metadata (including `<licenseUrl>`), OPC structure, and zero-targets invariants across all 5 RIDs in under a second without building FFmpeg:

```bash
python3 scripts/test-pack-nupkg.py
```

## Linting GitHub Actions Workflows

Validate all workflows under `.github/workflows/` with `actionlint` (replace `podman` with `docker` if preferred):

```bash
podman run --rm -v "$PWD":/repo:ro -w /repo docker.io/rhysd/actionlint:latest
```
