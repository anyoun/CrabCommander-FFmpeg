#!/usr/bin/env python3
"""
Offline validation tests for scripts/pack-nupkg.py:
  1. Packs and validates stub .nupkg archives for all 5 RIDs against NuGet.org
     metadata rules (including required <licenseUrl>), OPC structure, and pure
     data-only security invariants.
  2. Verifies negative cases fail validation:
     - missing <licenseUrl>
     - mismatched <licenseUrl>
     - injected build/evil.targets
     - injected lib/net8.0/Fake.dll
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def load_pack_module(script_path: Path):
    spec = importlib.util.spec_from_file_location("pack_nupkg", str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rewrite_zip(src: Path, dst: Path, transform) -> None:
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        transform(zin, zout)


def expect_invalid(label: str, fn) -> None:
    try:
        fn()
    except AssertionError as exc:
        print(f"[ok] rejected {label}: {exc}")
        return
    raise AssertionError(f"Expected validation failure for {label}, but it passed!")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    pack_script = repo_root / "scripts" / "pack-nupkg.py"
    versions_json = repo_root / "versions.json"
    versions = json.loads(versions_json.read_text(encoding="utf-8"))
    pack_mod = load_pack_module(pack_script)

    pkg_prefix = versions["package_prefix"]
    pkg_ver = pack_mod.compute_package_version(versions)
    rids = sorted(pack_mod.EXPECTED_LIBS.keys())

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        sample_nupkg = None
        sample_rid = "linux-x64"

        for rid in rids:
            lib_dir = tmp / f"libs-{rid}"
            out_dir = tmp / f"dist-{rid}"
            lib_dir.mkdir(parents=True, exist_ok=True)
            for name in pack_mod.EXPECTED_LIBS[rid]:
                (lib_dir / name).write_bytes(b"stub-native-binary:" + name.encode("ascii"))
            (lib_dir / "BUILD-INFO.json").write_text(
                json.dumps({"rid": rid, "configure_flags": ["--disable-encoders", "--disable-network"]}),
                encoding="utf-8",
            )

            proc = subprocess.run(
                [sys.executable, str(pack_script), rid, str(lib_dir), str(versions_json), str(out_dir)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                check=False,
            )
            if proc.returncode != 0:
                raise AssertionError(
                    f"pack-nupkg.py failed for {rid} (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
                )

            pkg_id = f"{pkg_prefix}.{rid}"
            nupkg_path = out_dir / f"{pkg_id}.{pkg_ver}.nupkg"
            if not nupkg_path.is_file():
                raise AssertionError(f"Missing expected output: {nupkg_path}")

            pack_mod.validate_nupkg(nupkg_path, rid, pkg_id, pkg_ver)
            print(f"[ok] {rid}: {nupkg_path.name} passed NuGet.org & OPC validation")
            if rid == sample_rid:
                sample_nupkg = nupkg_path

        assert sample_nupkg is not None
        sample_id = f"{pkg_prefix}.{sample_rid}"
        nuspec_name = f"{sample_id}.nuspec"

        # Negative test 1: missing <licenseUrl>
        missing_url = tmp / "missing-license-url.nupkg"
        def drop_license_url(zin, zout):
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == nuspec_name:
                    text = data.decode("utf-8")
                    lines = [ln for ln in text.splitlines() if "<licenseUrl>" not in ln]
                    data = ("\n".join(lines) + "\n").encode("utf-8")
                zout.writestr(info.filename, data)
        rewrite_zip(sample_nupkg, missing_url, drop_license_url)
        expect_invalid(
            "missing <licenseUrl>",
            lambda: pack_mod.validate_nupkg(missing_url, sample_rid, sample_id, pkg_ver),
        )

        # Negative test 2: mismatched <licenseUrl>
        wrong_url = tmp / "wrong-license-url.nupkg"
        def corrupt_license_url(zin, zout):
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == nuspec_name:
                    text = data.decode("utf-8").replace(
                        "https://licenses.nuget.org/LGPL-2.1-or-later",
                        "https://licenses.nuget.org/MIT",
                    )
                    data = text.encode("utf-8")
                zout.writestr(info.filename, data)
        rewrite_zip(sample_nupkg, wrong_url, corrupt_license_url)
        expect_invalid(
            "mismatched <licenseUrl>",
            lambda: pack_mod.validate_nupkg(wrong_url, sample_rid, sample_id, pkg_ver),
        )

        # Negative test 3: injected build/evil.targets
        evil_targets = tmp / "evil-targets.nupkg"
        def inject_targets(zin, zout):
            for info in zin.infolist():
                zout.writestr(info.filename, zin.read(info.filename))
            zout.writestr("build/evil.targets", b"<Project />")
        rewrite_zip(sample_nupkg, evil_targets, inject_targets)
        expect_invalid(
            "injected build/evil.targets",
            lambda: pack_mod.validate_nupkg(evil_targets, sample_rid, sample_id, pkg_ver),
        )

        # Negative test 4: injected lib/net8.0/Fake.dll
        evil_dll = tmp / "evil-dll.nupkg"
        def inject_dll(zin, zout):
            for info in zin.infolist():
                zout.writestr(info.filename, zin.read(info.filename))
            zout.writestr("lib/net8.0/Fake.dll", b"MZ")
        rewrite_zip(sample_nupkg, evil_dll, inject_dll)
        expect_invalid(
            "injected lib/net8.0/Fake.dll",
            lambda: pack_mod.validate_nupkg(evil_dll, sample_rid, sample_id, pkg_ver),
        )

    print("=== ALL PACK-NUPKG VALIDATION TESTS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
