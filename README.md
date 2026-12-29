# CrabCommander-FFmpeg

Minimal, auditable build repository producing **decoder-only, zero-GPL, zero-network `LGPL-2.1-or-later` FFmpeg 9.x native NuGet packages** (`CrabCommander.FFmpeg.Native.<rid>`) for [CrabCommander](https://github.com/anyoun/CrabCommander).

## Why This Repo Exists

Instead of trusting prebuilt binaries or third-party NuGet packages with build-time MSBuild `<Exec>` scripts, this repository:

1. Downloads **only 3 official upstream tarballs** pinned in [`versions.json`](versions.json) — **zero patches**:
   - **FFmpeg 9.0.x** (`https://ffmpeg.org/releases/`) — verified with **GnuPG** against the checked-in official FFmpeg Release Signing Key (`keys/ffmpeg-release-signing.asc`, fingerprint `FCF986EA15E6E293A5644F10B4322F04D67658D8`) **and** SHA-256.
   - **dav1d** (`https://downloads.videolan.org/pub/videolan/dav1d/`) — verified by SHA-256 (software AV1 decoding inside OS sandboxes).
   - **zlib** (`https://github.com/madler/zlib/releases/`) — verified by SHA-256 (zlib-compressed MKV tracks).
2. Compiles **decoder-only shared libraries** (`--disable-gpl --disable-nonfree --disable-encoders --disable-muxers --disable-filters --disable-avfilter --disable-devices --disable-avdevice --disable-network --disable-protocols --disable-programs --disable-doc --disable-autodetect --enable-zlib --enable-libdav1d`).
3. Emits **pure data-only `.nupkg` packages**: only the 5 core shared libraries (`avutil-61`, `avcodec-63`, `avformat-63`, `swresample-7`, `swscale-10`) + `FFmpeg-THIRD-PARTY-NOTICES.txt`. **Zero MSBuild `.targets`, zero managed DLLs.**
4. Builds natively on GitHub Actions across all 5 RIDs (`linux-x64`, `linux-arm64`, `osx-arm64`, `win-x64`, `win-arm64`), runs dependency-hygiene + custom-AVIO decode smoke tests on every runner, attaches GitHub artifact attestations and official corresponding source tarballs, and pushes to `nuget.org` via keyless **OIDC Trusted Publishing** (`NuGet/login`).

## Repository Layout

| Path | Purpose |
| :--- | :--- |
| `versions.json` | Single source of truth for FFmpeg, dav1d, and zlib versions, URLs, SHA-256s, and expected ABIs |
| `keys/ffmpeg-release-signing.asc` | Official FFmpeg release signing key (`FCF986EA15E6E293A5644F10B4322F04D67658D8`) |
| `scripts/fetch-and-verify.sh` | Downloads official tarballs, verifies PGP + SHA-256, and extracts sources |
| `scripts/build-unix.sh` | Builds static `zlib` + `dav1d` + decoder-only FFmpeg for `linux-x64`, `linux-arm64`, `osx-arm64` |
| `scripts/build-windows.sh` | Builds static `zlib` + `dav1d` + decoder-only FFmpeg (`/MT`) for `win-x64`, `win-arm64` |
| `scripts/smoke-test.py` | Verifies exact 5 libs, ABI versions, zero encoders, OS/GLIBC hygiene, and custom-AVIO demuxing |
| `scripts/pack-nupkg.py` | Packs pure data-only `.nupkg` with `FFmpeg-THIRD-PARTY-NOTICES.txt` and validates NuGet.org metadata |
| `scripts/test-pack-nupkg.py` | Offline validation tests for NuGet.org metadata, OPC structure, and zero-targets invariants |
| `test-samples/` | Synthetic H.264, 10-bit HEVC, VP9, AV1, and zlib-MKV samples tested on every RID |
| `docs/LOCAL-BUILD.md` | Instructions for running local builds, smoke tests, and workflow linting |
| `.github/workflows/build.yml` | Reusable 5-RID native build & smoke-test pipeline |
| `.github/workflows/ci.yml` | PR / push CI running `build.yml` |
| `.github/workflows/release.yml` | Tag `v9.0.*` / manual dispatch release + attestation + NuGet OIDC push |
| `.github/workflows/check-upstream.yml` | Weekly automated check for new `9.0.x` releases (PGP verify → 5-RID build & test → commit, tag, release, NuGet OIDC push) |

## Building & Testing Locally

See [`docs/LOCAL-BUILD.md`](docs/LOCAL-BUILD.md) for instructions on building locally with Podman/Docker, running `smoke-test.py`, testing libraries against CrabCommander, and linting workflows.

## Development Note

The build scripts, workflows, tests, and documentation in this repository were created with human-in-the-loop direction and review alongside AI assistance. The repository is intentionally kept small and self-contained—a handful of short scripts, zero upstream patches, pinned SHA-256 checksums, and official FFmpeg PGP signature verification—so that anyone can directly audit the entire build pipeline.

## License

- Build scripts, tests, and workflows in this repository: **MIT** (`LICENSE`).
- Distributed native binary NuGet packages: **`LGPL-2.1-or-later`** (FFmpeg `LGPL-2.1-or-later`, dav1d `BSD-2-Clause`, zlib `Zlib`). Corresponding source tarballs are attached to every GitHub Release.
