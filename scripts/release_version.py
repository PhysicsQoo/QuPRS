#!/usr/bin/env python3
"""Convert the shared Cargo release version to the corresponding PyPI version.

Rust releases use SemVer (for example 0.15.0-rc.2), while Python uses
PEP 440 (0.15.0rc2). Only the supported release spellings are admitted.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parents[1]
_CARGO = re.compile(
    r"^(?P<base>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)\."
    r"(?P<patch>0|[1-9][0-9]*)(?:-(?P<kind>alpha|beta|rc)\."
    r"(?P<number>0|[1-9][0-9]*))?$"
)


def python_from_cargo(cargo_version: str) -> str:
    match = _CARGO.fullmatch(cargo_version)
    if match is None:
        raise ValueError(f"Unsupported Cargo release version: {cargo_version!r}")
    base = ".".join(match.group(p) for p in ("base", "minor", "patch"))
    kind = match.group("kind")
    if kind is None:
        return base
    suffix = {"alpha": "a", "beta": "b", "rc": "rc"}[kind]
    return f"{base}{suffix}{match.group('number')}"


def version_key(version: str) -> tuple[int, int, int, int, int]:
    """Order supported Cargo versions: alpha < beta < rc < stable."""
    match = _CARGO.fullmatch(version) if isinstance(version, str) else None
    if match is None:
        raise ValueError(f"Unsupported Cargo release version: {version!r}")
    base = tuple(int(match.group(p)) for p in ("base", "minor", "patch"))
    rank = {"alpha": 0, "beta": 1, "rc": 2, None: 3}[match.group("kind")]
    return (*base, rank, int(match.group("number") or 0))


def cargo_version(root: Path = ROOT) -> str:
    manifest = root / "rust" / "Cargo.toml"
    return tomllib.loads(manifest.read_text())["workspace"]["package"]["version"]


def verify_source(root: Path = ROOT) -> tuple[str, str]:
    cargo = cargo_version(root)
    python = python_from_cargo(cargo)
    module = (root / "src" / "QuPRS" / "_version.py").read_text()
    actual = re.search(r'^__version__\s*=\s*"([^"]+)"', module, re.MULTILINE)
    if actual is None or actual.group(1) != python:
        raise ValueError(
            f"Cargo version {cargo} requires Python {python}, "
            f"found {actual.group(1) if actual else '<missing>'}"
        )
    return cargo, python


def _local_version_only(before: bytes, after: bytes, versions: dict[str, str]) -> None:
    """Require exact parsed lock equality except local path-package versions."""
    expected = tomllib.loads(before.decode())
    seen = set()
    for entry in expected["package"]:
        if "source" not in entry:
            name = entry["name"]
            if name not in versions or name in seen:
                raise ValueError(f"Unexpected local lock package: {name}")
            seen.add(name)
            entry["version"] = versions[name]
    if seen != set(versions) or tomllib.loads(after.decode()) != expected:
        raise ValueError("Cargo lock synchronization changed more than local package versions")


def sync_local_locks(*, offline: bool = False) -> None:
    """Synchronize bumped path-package versions without updating dependencies."""
    from stage_rust_crate_candidate import stage

    version, _ = verify_source()
    workspace = tomllib.loads((ROOT / "rust/Cargo.toml").read_text())["workspace"]
    names = [
        tomllib.loads((ROOT / "rust" / member / "Cargo.toml").read_text())["package"]["name"]
        for member in workspace["members"]
    ]
    benchmark = tomllib.loads((ROOT / "benchmarks/rust_core/Cargo.toml").read_text())["package"]
    specs = {
        "rust/Cargo.lock": {name: version for name in names},
        "rust/quprs/Cargo.lock": {"quprs": version},
        "benchmarks/rust_core/Cargo.lock": {"quprs": version, benchmark["name"]: benchmark["version"]},
    }
    before = {path: (ROOT / path).read_bytes() for path in specs}
    with tempfile.TemporaryDirectory(prefix="quprs-local-lock-sync-") as directory:
        temp = Path(directory)
        # Cargo resolves the real workspace manifests and path layout, but all
        # lock updates are isolated until every registry/package record agrees.
        ignore = shutil.ignore_patterns("target", ".git", "__pycache__", "*.pyc")
        shutil.copytree(ROOT / "rust", temp / "rust", ignore=ignore)
        shutil.copytree(ROOT / "benchmarks/rust_core", temp / "benchmarks/rust_core", ignore=ignore)
        stage(temp / "standalone", _lock_sync=True)
        manifests = {
            "rust/Cargo.lock": temp / "rust/Cargo.toml",
            "rust/quprs/Cargo.lock": temp / "standalone/Cargo.toml",
            "benchmarks/rust_core/Cargo.lock": temp / "benchmarks/rust_core/Cargo.toml",
        }
        after = {}
        for path, manifest in manifests.items():
            command = ["cargo", "update", "--workspace", "--manifest-path", str(manifest)]
            if offline:
                command.append("--offline")
            subprocess.run(command, cwd=ROOT, check=True)
            after[path] = manifest.with_name("Cargo.lock").read_bytes()
            _local_version_only(before[path], after[path], specs[path])
        if any((ROOT / path).read_bytes() != content for path, content in before.items()):
            raise ValueError("Source lock changed during sync; retry on an unchanged checkout")
        if verify_source()[0] != version:
            raise ValueError("Workspace version changed during sync")
        for path, content in after.items():
            if content != before[path]:
                (ROOT / path).write_bytes(content)
                print(f"Synchronized {path}")
            else:
                print(f"Already synchronized {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--kind", choices=["cargo", "python", "tag"])
    mode.add_argument("--sync-local-locks", action="store_true",
                      help="sync all three path-package locks after a version bump")
    parser.add_argument("--offline", action="store_true",
                        help="use the local Cargo cache for lock synchronization")
    args = parser.parse_args()
    if args.sync_local_locks:
        sync_local_locks(offline=args.offline)
        return
    if args.offline:
        parser.error("--offline requires --sync-local-locks")
    cargo, python = verify_source()
    print({"cargo": cargo, "python": python, "tag": f"v{cargo}"}[args.kind])


if __name__ == "__main__":
    main()
