#!/usr/bin/env python3
"""Produce ONE shared Rust corresponding-source candidate, not authorization.

The sealed sdist and checksum-verified Cargo vendor tree cover the Rust
source inputs including vendored GMP/MPFR. Rebuilding from this bundle and
covering system/bundled shared libraries and external solver binaries remain
separate mandatory distribution review items.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def sha(p):
    return hashlib.file_digest(p.open("rb"), "sha256").hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dist-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    archives = sorted(a.dist_dir.glob("*.tar.gz"))
    require(len(archives) == 1, "expected single sealed sdist")
    sdist = archives[0].resolve()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    pin = json.loads((ROOT / "scripts/web/rawmocs-release.json").read_text())
    with tempfile.TemporaryDirectory(prefix="quprs-native-source-") as tmp:
        root = Path(tmp) / "native-source"
        root.mkdir()
        with tarfile.open(sdist, "r:gz") as tar:
            require(all(r.isfile() or r.isdir() for r in tar.getmembers()), "unexpected sdist entry")
            tar.extractall(root, filter="data")
        project = root / sdist.name.removesuffix(".tar.gz")
        lock = project / "rust/Cargo.lock"
        require(lock.is_file(), "sealed lock absent")
        vendor = root / "vendor"
        subprocess.run(["cargo", "vendor", "--locked", "--versioned-dirs",
                        "--manifest-path", str(project / "rust/python_ffi/Cargo.toml"),
                        str(vendor)], cwd=project, check=True, timeout=600)
        packages = tomllib.loads(lock.read_text())["package"]
        registry = [r for r in packages if r.get("source", "").startswith("registry+")]
        require(len(registry) == len(list(vendor.iterdir())), "vendor coverage mismatch")
        for package in registry:
            name = package["name"] + "-" + package["version"]
            path = vendor / name
            checksum = json.loads((path / ".cargo-checksum.json").read_text())
            require(checksum["package"] == package["checksum"], "registry mismatch " + name)
            require(not any(f.is_symlink() for f in path.rglob("*")), "vendor symlink " + name)
            actual = {f.relative_to(path).as_posix(): sha(f) for f in path.rglob("*")
                      if f.is_file() and f.name != ".cargo-checksum.json"}
            require(actual == checksum["files"], "vendor file inventory mismatch " + name)
        for name in ("rug-1.30.0", "gmp-mpfr-sys-1.7.1"):
            require(any(f.is_file() and f.name.upper().startswith(("LICENSE", "COPYING"))
                        for f in (vendor / name).rglob("*")), "missing native notices " + name)
        rawmocs = [r for r in registry if r["name"] == "rawmocs"]
        require(len(rawmocs) == 1 and rawmocs[0]["version"] == pin["version"] and
                rawmocs[0]["checksum"] == pin["assets"]["rawmocs-" + pin["version"] + ".crate"]["sha256"],
                "incorrect RaWMoCS pin")
        shutil.copyfile(sdist, root / sdist.name)
        shutil.copyfile(ROOT / "scripts/web/rawmocs-release.json", root / "rawmocs-release.json")
        for name in ("LICENSE.md", "NOTICE.md"):
            shutil.copyfile(ROOT / name, root / name)
        for name in ("gpmc-release.txt", "ganak-release.txt"):
            shutil.copyfile(ROOT / "src/QuPRS/utils" / name, root / name)
        (root / "REBUILD.md").write_text(
            "# QuPRS native Rust source candidate\n\n"
            "The exact sealed project and Cargo vendor tree are included. "
            "All registry package and file checksums were verified.\n\n"
            "From the project directory, configure Cargo source replacement to the sibling "
            "vendor directory, then use maturin build --locked --offline --features rawmocs-native. "
            "System GMP/MPFR headers, CMake, pkg-config and build tools are required; "
            "external solver provisioning must use the included pinned manifests. "
            "This command is a proposed rebuild recipe, not a verified relink witness.\n\n"
            "The included upstream GMP/MPFR and Rust dependency licenses retain their terms. "
            "Review and supply the matching system-library and external solver source, "
            "toolchain and actual build inputs, and verify a modified-library relink before distribution. "
            "This candidate is not approved for redistribution.\n")
        receipt = {"schema": 1, "status": "RUST_SOURCE_CANDIDATE_ONLY",
                   "revision": output("git", "rev-parse", "HEAD"),
                   "tree": output("git", "rev-parse", "HEAD^{tree}"),
                   "rustc": output("rustc", "-vV"),
                   "sdist": {"name": sdist.name, "sha256": sha(sdist)},
                   "lock_sha256": sha(lock), "registry_count": len(registry),
                   "rawmocs_version": pin["version"], "distribution_authorized": False,
                   "publication_authorized": False,
                   "pending": ["exact wheel binding", "system and external binary corresponding sources",
                               "offline build replay", "modified library relink", "owner review"]}
        (root / "source-candidate.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        archive = out / "quprs-native-rust-source-candidate.tar.gz"
        with tarfile.open(archive, "w:gz", compresslevel=1) as tar:
            tar.add(root, arcname=root.name)
        receipt["archive"] = {"name": archive.name, "sha256": sha(archive)}
        (out / "source-candidate.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        print("QUPRS_RUST_SOURCE_CANDIDATE_PASS", receipt["archive"]["sha256"], flush=True)


if __name__ == "__main__":
    main()
