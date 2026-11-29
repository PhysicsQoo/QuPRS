#!/usr/bin/env python3
"""Seal the actual Maturin sdist workspace with the admitted dependency set.

Maturin may prune workspace members or omit optional-feature packages from
the archive's lock. Normalize only at production, never at installation.
All resulting package identities must already be in the source lock.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identities(raw):
    rows = tomllib.loads(raw.decode("utf-8"))["package"]
    items = {(r["name"], r["version"], r.get("source"), r.get("checksum")) for r in rows}
    require(len(items) == len(rows), "duplicate Cargo lock identity")
    return items


def validate_subset(source, candidate, version, checksum):
    expected = ("rawmocs", version, REGISTRY, checksum)
    require(expected in source and expected in candidate, "missing or changed RaWMoCS registry pin")
    require({r for r in candidate if r[0] == "rawmocs"} == {expected}, "unexpected RaWMoCS identity")
    require(candidate <= source, "sdist resolution introduced unpinned dependencies: " + repr(candidate - source))


def metadata(root, *, native, locked, offline):
    cmd = ["cargo", "metadata", "--format-version", "1",
           "--manifest-path", str(root / "rust/python_ffi/Cargo.toml")]
    if native:
        cmd.extend(["--features", "rawmocs-native"])
    if locked:
        cmd.append("--locked")
    if offline:
        cmd.append("--offline")
    result = json.loads(subprocess.check_output(cmd, cwd=root, timeout=240))
    if native:
        packages = {p["id"]: p for p in result["packages"]}
        nodes = {n["id"]: n for n in result["resolve"]["nodes"]}
        ffi = [p for p in packages.values() if p["name"] == "quprs_python" and p["source"] is None]
        require(len(ffi) == 1 and "rawmocs-native" in nodes[ffi[0]["id"]]["features"],
                "missing native FFI feature")
        require(any(packages[n]["name"] == "rawmocs" and packages[n]["source"] == REGISTRY
                    for n in nodes), "native registry dependency not resolved")
    return result


def seal(archive):
    source_bytes = (ROOT / "rust/Cargo.lock").read_bytes()
    source = identities(source_bytes)
    pin = json.loads((ROOT / "scripts/web/rawmocs-release.json").read_text())
    v = pin["version"]
    checksum = pin["assets"][f"rawmocs-{v}.crate"]["sha256"]
    # Populate the Cargo cache from the admitted full workspace, without
    # compiling or changing its lockfile. The extracted workspace resolves
    # offline against this cache and the original exact lock.
    metadata(ROOT, native=True, locked=True, offline=False)
    require((ROOT / "rust/Cargo.lock").read_bytes() == source_bytes, "source lock changed")
    with tempfile.TemporaryDirectory(prefix="quprs-sdist-") as tmp:
        folder = Path(tmp)
        with tarfile.open(archive, "r:gz") as tar:
            rows = tar.getmembers()
            names = [r.name for r in rows]
            require(len(names) == len(set(names)), "duplicate archive member")
            for r in rows:
                p = PurePosixPath(r.name)
                require(p.parts and not p.is_absolute() and ".." not in p.parts
                        and (r.isfile() or r.isdir()), "unsafe archive member")
            roots = {PurePosixPath(n).parts[0] for n in names}
            require(len(roots) == 1, "expected single sdist root")
            root = folder / roots.pop()
            lock_name = root.name + "/rust/Cargo.lock"
            require(names.count(lock_name) == 1 and tar.getmember(lock_name).isfile(),
                    "missing sdist lock")
            tar.extractall(folder, filter="data")
        lock = root / "rust/Cargo.lock"
        before = lock.read_bytes()
        # Cargo may prune the full workspace graph for the packaged workspace.
        # Starting from the source lock prevents unconstrained version selection.
        lock.write_bytes(source_bytes)
        metadata(root, native=True, locked=False, offline=True)
        sealed = lock.read_bytes()
        validate_subset(source, identities(sealed), v, checksum)
        # Both consumer modes must work with the exact same immutable bytes.
        for native in (False, True):
            metadata(root, native=native, locked=True, offline=True)
            require(lock.read_bytes() == sealed, "locked metadata mutated archive lock")
        if before != sealed:
            # Replace only the Cargo.lock member. Preserve all other members
            # and their metadata. Do not publish a partial rewritten archive.
            output = archive.with_name(archive.name + ".tmp")
            try:
                with tarfile.open(archive, "r:gz") as old, output.open("wb") as raw:
                    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
                        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as new:
                            for row in old.getmembers():
                                if row.name == lock_name:
                                    row.size = len(sealed)
                                    new.addfile(row, io.BytesIO(sealed))
                                else:
                                    new.addfile(row, old.extractfile(row) if row.isfile() else None)
                with tarfile.open(output, "r:gz") as check:
                    require(check.extractfile(lock_name).read() == sealed, "repack lock mismatch")
                    require([r.name for r in check.getmembers()] == names, "repack inventory mismatch")
                os.replace(output, archive)
            finally:
                output.unlink(missing_ok=True)
        print("SDIST_LOCKFILE_SEALED", archive.name, hashlib.sha256(sealed).hexdigest(),
              "packages", len(identities(sealed)), "changed", before != sealed, flush=True)


def self_test():
    pin = ("rawmocs", "0.5.1", REGISTRY, "a" * 64)
    other = ("dependency", "1.0.0", REGISTRY, "b" * 64)
    validate_subset({pin, other}, {pin}, "0.5.1", pin[3])
    for bad in (set(), {pin, ("dependency", "2.0.0", REGISTRY, "b" * 64)},
                {("rawmocs", "0.5.1", REGISTRY, "0" * 64)},
                {pin, ("rawmocs", "0.5.0", REGISTRY, "a" * 64)}):
        try:
            validate_subset({pin, other}, bad, "0.5.1", pin[3])
        except ValueError:
            continue
        raise AssertionError("invalid lock accepted")
    print("SDIST_LOCKFILE_NEGATIVE_CONTROLS_PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        require(args.dist_dir is not None, "--dist-dir required")
        archives = list(args.dist_dir.glob("*.tar.gz"))
        require(len(archives) == 1, "expected exactly one sdist")
        seal(archives[0].resolve())
