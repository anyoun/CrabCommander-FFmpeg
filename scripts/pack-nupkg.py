#!/usr/bin/env python3
"""
Pack the 5 canonical decoder-only FFmpeg shared libraries into a pure data-only
NuGet package (.nupkg):
  - NO build/ or buildTransitive/*.targets scripts (zero build-time code execution)
  - NO managed wrapper DLLs
  - Includes FFmpeg-THIRD-PARTY-NOTICES.txt with exact source URLs, SHA-256s,
    configure flags, and LGPL-2.1 / BSD-2-Clause / Zlib license notices.
"""

import argparse
import json
import zipfile
from pathlib import Path
from typing import List, Set

EXPECTED_LIBS = {
    "linux-x64": ["libavutil.so.61", "libavcodec.so.63", "libavformat.so.63", "libswresample.so.7", "libswscale.so.10"],
    "linux-arm64": ["libavutil.so.61", "libavcodec.so.63", "libavformat.so.63", "libswresample.so.7", "libswscale.so.10"],
    "osx-arm64": ["libavutil.61.dylib", "libavcodec.63.dylib", "libavformat.63.dylib", "libswresample.7.dylib", "libswscale.10.dylib"],
    "win-x64": ["avutil-61.dll", "avcodec-63.dll", "avformat-63.dll", "swresample-7.dll", "swscale-10.dll"],
    "win-arm64": ["avutil-61.dll", "avcodec-63.dll", "avformat-63.dll", "swresample-7.dll", "swscale-10.dll"],
}


def compute_package_version(versions: dict) -> str:
    ff_ver = versions["ffmpeg"]["version"]
    rev = int(versions.get("package_revision", 0))
    return ff_ver if rev == 0 else f"{ff_ver}.{rev}"


def build_content_types_xml(extensions: Set[str]) -> str:
    defaults = {
        "rels": "application/vnd.openxmlformats-package.relationships+xml",
        "nuspec": "application/octet",
        "txt": "text/plain",
        "_": "application/octet",
    }
    for ext in sorted(extensions):
        if ext and ext not in defaults:
            defaults[ext] = "application/octet"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
    ]
    for ext, ctype in defaults.items():
        lines.append(f'  <Default Extension="{ext}" ContentType="{ctype}" />')
    lines.append("</Types>")
    return "\n".join(lines) + "\n"


def build_rels_xml(pkg_id: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        f'  <Relationship Type="http://schemas.microsoft.com/packaging/2010/07/manifest" Target="/{pkg_id}.nuspec" Id="R1" />\n'
        "</Relationships>\n"
    )


def build_nuspec(pkg_id: str, pkg_ver: str, rid: str, versions: dict, repo_url: str) -> str:
    ff = versions["ffmpeg"]
    dav = versions["dav1d"]
    zl = versions["zlib"]
    return f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://schemas.microsoft.com/packaging/2013/05/nuspec.xsd">
  <metadata>
    <id>{pkg_id}</id>
    <version>{pkg_ver}</version>
    <authors>Will Thomas; FFmpeg; VideoLAN (dav1d); Mark Adler (zlib)</authors>
    <requireLicenseAcceptance>false</requireLicenseAcceptance>
    <license type="expression">LGPL-2.1-or-later</license>
    <projectUrl>{repo_url}</projectUrl>
    <description>Auditable, decoder-only LGPL-2.1-or-later FFmpeg {ff['version']} native shared libraries (avutil-61, avcodec-63, avformat-63, swresample-7, swscale-10) with statically linked dav1d {dav['version']} and zlib {zl['version']} for {rid}. Pure data-only package with zero MSBuild targets and zero managed assemblies.</description>
    <tags>ffmpeg native decoder-only lgpl {rid}</tags>
    <repository type="git" url="{repo_url}" />
    <dependencies>
      <group targetFramework="net8.0" />
    </dependencies>
  </metadata>
</package>
"""


def build_notices(rid: str, pkg_ver: str, versions: dict, build_info: dict, repo_url: str) -> str:
    ff = versions["ffmpeg"]
    dav = versions["dav1d"]
    zl = versions["zlib"]
    flags = " ".join(build_info.get("configure_flags", []))
    release_url = f"{repo_url.rstrip('/')}/releases/tag/v{pkg_ver}"
    return f"""CrabCommander.FFmpeg.Native.{rid} {pkg_ver}
================================================================================

EFFECTIVE LICENSE: LGPL-2.1-or-later (GNU Lesser General Public License v2.1+)

This package ships decoder-only, zero-GPL, zero-network native shared libraries
built strictly from official, cryptographically verified upstream source tarballs
(no source patches):

  1. FFmpeg {ff['version']} (LGPL-2.1-or-later)
     URL:     {ff['url']}
     SHA-256: {ff['sha256']}
     PGP Key: {ff['gpg_fingerprint']} (FFmpeg release signing key)

  2. dav1d {dav['version']} (BSD-2-Clause, statically linked)
     URL:     {dav['url']}
     SHA-256: {dav['sha256']}

  3. zlib {zl['version']} (Zlib License, statically linked)
     URL:     {zl['url']}
     SHA-256: {zl['sha256']}

Corresponding source tarballs and build scripts for this release:
  {release_url}

FFmpeg configure flags ({rid}):
  {flags}

================================================================================
THIRD-PARTY LICENSE SUMMARY
================================================================================

- FFmpeg: GNU Lesser General Public License v2.1 or later (LGPL-2.1-or-later)
  https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html
  These shared libraries are dynamically loaded by CrabCommander and can be
  replaced by any ABI-compatible LGPL FFmpeg 9.0.x build via CRABCOMMANDER_FFMPEG_DIR.

- dav1d: BSD 2-Clause License
  Copyright (c) 2018-2026, VideoLAN and dav1d authors.
  Redistribution and use in source and binary forms, with or without modification,
  are permitted provided that the following conditions are met:
  1. Redistributions of source code must retain the above copyright notice, this
     list of conditions and the following disclaimer.
  2. Redistributions in binary form must reproduce the above copyright notice,
     this list of conditions and the following disclaimer in the documentation
     and/or other materials provided with the distribution.
  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
  AND ANY EXPRESS OR IMPLIED WARRANTIES ARE DISCLAIMED.

- zlib: zlib License
  Copyright (C) 1995-2026 Jean-loup Gailly and Mark Adler.
  This software is provided 'as-is', without any express or implied warranty.
  Permission is granted to anyone to use this software for any purpose, including
  commercial applications, and to alter it and redistribute it freely, subject to
  preserving origin attribution and marking altered source versions.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Pack decoder-only FFmpeg shared libs into a pure data-only .nupkg.")
    parser.add_argument("rid", choices=sorted(EXPECTED_LIBS.keys()))
    parser.add_argument("lib_dir", type=Path)
    parser.add_argument("versions_json", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--repo-url", default="https://github.com/anyoun/CrabCommander-FFmpeg")
    args = parser.parse_args()

    versions = json.loads(args.versions_json.read_text(encoding="utf-8"))
    pkg_prefix = versions["package_prefix"]
    pkg_ver = compute_package_version(versions)
    pkg_id = f"{pkg_prefix}.{args.rid}"

    build_info_path = args.lib_dir / "BUILD-INFO.json"
    build_info = json.loads(build_info_path.read_text(encoding="utf-8")) if build_info_path.exists() else {}

    expected = EXPECTED_LIBS[args.rid]
    lib_paths: List[Path] = []
    for name in expected:
        p = args.lib_dir / name
        if not p.is_file():
            raise FileNotFoundError(f"Missing expected library: {p}")
        lib_paths.append(p)

    extensions = {p.suffix.lstrip(".") for p in lib_paths if p.suffix}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    nupkg_path = args.out_dir / f"{pkg_id}.{pkg_ver}.nupkg"

    with zipfile.ZipFile(nupkg_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("[Content_Types].xml", build_content_types_xml(extensions))
        zf.writestr("_rels/.rels", build_rels_xml(pkg_id))
        zf.writestr(f"{pkg_id}.nuspec", build_nuspec(pkg_id, pkg_ver, args.rid, versions, args.repo_url))
        zf.writestr("lib/net8.0/_._", b"")
        notices = build_notices(args.rid, pkg_ver, versions, build_info, args.repo_url)
        zf.writestr(f"runtimes/{args.rid}/native/FFmpeg-THIRD-PARTY-NOTICES.txt", notices)
        for p in lib_paths:
            zf.write(p, arcname=f"runtimes/{args.rid}/native/{p.name}")

    raw_mb = sum(p.stat().st_size for p in lib_paths) / (1024 * 1024)
    pkg_mb = nupkg_path.stat().st_size / (1024 * 1024)
    print(f"Packed {nupkg_path.name}: {pkg_mb:.2f} MB compressed ({raw_mb:.2f} MB raw, {len(lib_paths)} libs, 0 targets, 0 DLLs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
