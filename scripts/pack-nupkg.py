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
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import List, Set

LICENSE_EXPRESSION = "LGPL-2.1-or-later"
LICENSE_URL = f"https://licenses.nuget.org/{LICENSE_EXPRESSION}"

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
    <license type="expression">{LICENSE_EXPRESSION}</license>
    <licenseUrl>{LICENSE_URL}</licenseUrl>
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


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def validate_nupkg(nupkg_path: Path, rid: str, expected_id: str, expected_version: str) -> None:
    """Validate NuGet.org metadata, OPC integrity, and pure data-only security invariants."""
    expected_nuspec_name = f"{expected_id}.nuspec"
    expected_native_files = set(EXPECTED_LIBS[rid]) | {"FFmpeg-THIRD-PARTY-NOTICES.txt"}
    expected_native_prefix = f"runtimes/{rid}/native/"

    with zipfile.ZipFile(nupkg_path, "r") as zf:
        infos = zf.infolist()
        names = [info.filename for info in infos]

        # 1. No duplicate ZIP entries and every entry's actual byte length matches ZipInfo.file_size.
        seen: Set[str] = set()
        for info in infos:
            if info.filename in seen:
                raise AssertionError(f"Duplicate ZIP entry in {nupkg_path.name}: {info.filename}")
            seen.add(info.filename)
            raw = zf.read(info.filename)
            if len(raw) != info.file_size:
                raise AssertionError(
                    f"Size mismatch for {info.filename}: header={info.file_size}, actual={len(raw)}"
                )

        # 2. Pure data-only security checks.
        for name in names:
            low = name.lower()
            for forbidden_dir in ("build/", "buildtransitive/", "tools/", "analyzers/"):
                if low.startswith(forbidden_dir):
                    raise AssertionError(f"Forbidden directory entry in .nupkg: {name}")
            if low.endswith(".targets") or low.endswith(".props"):
                raise AssertionError(f"Forbidden MSBuild file in .nupkg: {name}")
            if low.startswith("lib/") and name != "lib/net8.0/_._":
                raise AssertionError(f"Unexpected entry under lib/ (must be data-only): {name}")

        actual_native = {
            name[len(expected_native_prefix):]
            for name in names
            if name.startswith(expected_native_prefix)
        }
        if actual_native != expected_native_files:
            raise AssertionError(
                f"Unexpected native files under {expected_native_prefix}: "
                f"expected {sorted(expected_native_files)}, got {sorted(actual_native)}"
            )
        extra_runtime_entries = [
            name for name in names
            if name.startswith("runtimes/") and not name.startswith(expected_native_prefix)
        ]
        if extra_runtime_entries:
            raise AssertionError(f"Unexpected runtimes/ entries: {extra_runtime_entries}")

        # 3. Exactly one root .nuspec, valid UTF-8 NFC normalized.
        nuspec_candidates = [n for n in names if n.lower().endswith(".nuspec")]
        if nuspec_candidates != [expected_nuspec_name]:
            raise AssertionError(
                f"Expected single root nuspec [{expected_nuspec_name}], got {nuspec_candidates}"
            )
        nuspec_text = zf.read(expected_nuspec_name).decode("utf-8")
        if unicodedata.normalize("NFC", nuspec_text) != nuspec_text:
            raise AssertionError(f"{expected_nuspec_name} is not Unicode NFC normalized")

        root = ET.fromstring(nuspec_text)
        metadata = None
        for child in root:
            if _strip_ns(child.tag) == "metadata":
                metadata = child
                break
        if metadata is None:
            raise AssertionError(f"Missing <metadata> in {expected_nuspec_name}")

        fields = {}
        license_elem = None
        repo_elem = None
        for child in metadata:
            tag = _strip_ns(child.tag)
            fields[tag] = (child.text or "").strip()
            if tag == "license":
                license_elem = child
            elif tag == "repository":
                repo_elem = child

        if fields.get("id") != expected_id:
            raise AssertionError(f"<id> mismatch: expected {expected_id}, got {fields.get('id')!r}")
        if fields.get("version") != expected_version:
            raise AssertionError(
                f"<version> mismatch: expected {expected_version}, got {fields.get('version')!r}"
            )
        if not fields.get("authors"):
            raise AssertionError("Missing or empty <authors>")
        if not fields.get("description"):
            raise AssertionError("Missing or empty <description>")

        if license_elem is None or license_elem.attrib.get("type") != "expression":
            raise AssertionError("Missing <license type=\"expression\">")
        license_expr = (license_elem.text or "").strip()
        if not license_expr:
            raise AssertionError("Empty <license type=\"expression\">")
        expected_license_url = f"https://licenses.nuget.org/{license_expr}"
        if fields.get("licenseUrl") != expected_license_url:
            raise AssertionError(
                f"<licenseUrl> must be {expected_license_url!r} when <license type=\"expression\"> "
                f"is {license_expr!r}, got {fields.get('licenseUrl')!r}"
            )

        if not fields.get("projectUrl", "").startswith("https://"):
            raise AssertionError(f"<projectUrl> must start with https://, got {fields.get('projectUrl')!r}")
        if repo_elem is None or repo_elem.attrib.get("type") != "git":
            raise AssertionError("Missing <repository type=\"git\">")
        if not repo_elem.attrib.get("url", "").startswith("https://"):
            raise AssertionError(
                f"<repository url> must start with https://, got {repo_elem.attrib.get('url')!r}"
            )

        # 4. _rels/.rels manifest relationship check.
        if "_rels/.rels" not in seen:
            raise AssertionError("Missing _rels/.rels")
        rels_root = ET.fromstring(zf.read("_rels/.rels").decode("utf-8"))
        manifest_targets = [
            el.attrib.get("Target")
            for el in rels_root
            if _strip_ns(el.tag) == "Relationship"
            and el.attrib.get("Type") == "http://schemas.microsoft.com/packaging/2010/07/manifest"
        ]
        if manifest_targets != [f"/{expected_nuspec_name}"]:
            raise AssertionError(
                f"Expected manifest Target [/{expected_nuspec_name}], got {manifest_targets}"
            )

        # 5. [Content_Types].xml covers every non-empty file extension.
        if "[Content_Types].xml" not in seen:
            raise AssertionError("Missing [Content_Types].xml")
        ct_root = ET.fromstring(zf.read("[Content_Types].xml").decode("utf-8"))
        declared_exts = {
            el.attrib.get("Extension", "").lower()
            for el in ct_root
            if _strip_ns(el.tag) == "Default"
        }
        for name in names:
            if name in ("[Content_Types].xml",):
                continue
            ext = Path(name).suffix.lstrip(".").lower()
            if ext and ext not in declared_exts:
                raise AssertionError(
                    f"[Content_Types].xml missing <Default Extension=\"{ext}\"> for {name}"
                )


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

    validate_nupkg(nupkg_path, args.rid, pkg_id, pkg_ver)

    raw_mb = sum(p.stat().st_size for p in lib_paths) / (1024 * 1024)
    pkg_mb = nupkg_path.stat().st_size / (1024 * 1024)
    print(f"Packed & validated {nupkg_path.name}: {pkg_mb:.2f} MB compressed ({raw_mb:.2f} MB raw, {len(lib_paths)} libs, 0 targets, 0 DLLs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
