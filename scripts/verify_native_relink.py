#!/usr/bin/env python3
"""One Linux x64 modified-vendored-MPFR witness; never a release wheel.

The source candidate and original wheel must be exact same-tree artifacts.
This tests the Rust extension only; system GMP/MPFR and external solver
redistribution remain separate obligations.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import subprocess
import sys
import tarfile
import tempfile
import zipfile

MARKER = b"QUPRS_TEST_ONLY_MPFR_RELINK"
CRATE = "gmp-mpfr-sys-1.7.1"
REL = "mpfr-4.2.2-c/src/get_str.c"
ANCHOR = b"  /* Is the base argument valid? Valid values are -36 to -2 and 2 to 62. */"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def extension(wheel):
    with zipfile.ZipFile(wheel) as z:
        names = [n for n in z.namelist() if "_pathsum_rust" in n and n.endswith(".so")]
        require(len(names) == 1, "expected one native extension")
        return names[0], z.read(names[0])


def prepare(source, receipt, wheel, linkage, tree, work):
    r = json.loads(receipt.read_text())
    l = json.loads(linkage.read_text())
    require(r["tree"] == l["tree"] == tree, "source/wheel tree mismatch")
    require(r["status"] == "RUST_SOURCE_CANDIDATE_ONLY" and
            l["status"] == "REGISTRY_NOTICE_REPACK_PASS", "unverified candidate")
    require(digest(source) == r["archive"]["sha256"] == l["source_archive_sha256"],
            "source archive mismatch")
    require(wheel.name == l["wheel"] and digest(wheel) == l["sha256"],
            "wheel mismatch")
    require("manylinux_2_28_x86_64" in wheel.name, "wrong witness platform")
    name, binary = extension(wheel)
    require(sha(binary) == l["native_members"][name] and MARKER not in binary,
            "original extension mismatch")
    with tarfile.open(source, "r:gz") as tar:
        seen = set()
        for row in tar.getmembers():
            p = PurePosixPath(row.name)
            require(p.parts and p.parts[0] == "native-source" and not p.is_absolute()
                    and ".." not in p.parts and row.name not in seen
                    and (row.isfile() or row.isdir()), "unsafe source member")
            seen.add(row.name)
        tar.extractall(work, filter="data")
    root = work / "native-source"
    projects = [p for p in root.iterdir() if p.is_dir() and (p / "rust/Cargo.lock").is_file()]
    require(len(projects) == 1, "ambiguous project")
    project = projects[0]
    lock = project / "rust/Cargo.lock"
    require(digest(lock) == r["lock_sha256"], "lock mismatch")
    crate = root / "vendor" / CRATE
    target = crate / REL
    original = target.read_bytes()
    checksum = crate / ".cargo-checksum.json"
    c = json.loads(checksum.read_text())
    require(c["files"][REL] == sha(original) and original.count(ANCHOR) == 1
            and MARKER not in original, "unexpected MPFR source")
    modified = b"#include <stdio.h>\n" + original.replace(
        ANCHOR, b'  fputs ("' + MARKER + b'\\n", stderr);\n' + ANCHOR)
    target.write_bytes(modified)
    c["files"][REL] = sha(modified)
    checksum.write_text(json.dumps(c, sort_keys=True) + "\n")
    home = work / "cargo-home"
    home.mkdir()
    (home / "config.toml").write_text(
        '[source.crates-io]\nreplace-with = "vendored-sources"\n'
        '[source.vendored-sources]\ndirectory = ' + json.dumps(str(root / "vendor")) + '\n')
    result = {"schema": 1, "status": "RELINK_PREPARATION_PASS",
              "tree": tree, "source_sha256": digest(source), "original_wheel_sha256": digest(wheel),
              "original_mpfr_sha256": sha(original), "modified_mpfr_sha256": sha(modified),
              "lock_sha256": digest(lock), "test_only": True, "distribution_authorized": False}
    return project, home, lock, result


def run_api(wheel, work, expected):
    envdir = work / ("modified-env" if expected else "original-env")
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(envdir)], check=True)
    py = envdir / "bin/python"
    subprocess.run([str(py), "-m", "pip", "install", "--no-index", "--no-deps",
                    "--force-reinstall", str(wheel)], check=True)
    program = """
from pathlib import Path
import sysconfig
from qiskit import QuantumCircuit
import QuPRS._pathsum_rust as native
from QuPRS import check_equivalence
assert Path(native.__file__).resolve().is_relative_to(Path(sysconfig.get_path('platlib')).resolve())
a = QuantumCircuit(1)
b = QuantumCircuit(1); b.h(0); b.h(0)
c = QuantumCircuit(1); c.x(0)
for other, expected in [(b, True), (c, False)]:
    result = check_equivalence(a, other, method='wmc_only', backend='rust',
                               tool_name='rawmocs', timeout=60, safe_mode=False)
    assert result.wmc_solver_invoked and result.tool_name == 'rawmocs', result
    assert (result.equivalent in {'equivalent', 'equivalent*'} if expected
            else result.equivalent == 'not_equivalent'), result
print('QUPRS_RELINK_API_PASS')
"""
    p = subprocess.run([str(py), "-I", "-c", program], cwd=work, check=True,
                       capture_output=True, timeout=120)
    require((MARKER in p.stderr) == expected, "modified-library runtime marker mismatch")
    return p.stdout + p.stderr


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "receipt", "wheel", "linkage", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--tree", required=True)
    p.add_argument("--prepare-only", action="store_true")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="quprs-relink-") as tmp:
        work = Path(tmp)
        project, home, lock, result = prepare(a.source.resolve(), a.receipt.resolve(),
                                              a.wheel.resolve(), a.linkage.resolve(), a.tree, work)
        if not a.prepare_only:
            require(platform.system() == "Linux" and platform.machine() == "x86_64"
                    and sys.version_info[:2] == (3, 12), "requires Linux x64 CP312")
            env = dict(os.environ, CARGO_HOME=str(home), CARGO_NET_OFFLINE="true",
                       CARGO_TARGET_DIR=str(work / "target"), GMP_MPFR_SYS_CACHE="_",
                       QUPRS_SOLVER_PROVISION="external")
            env.pop("QUPRS_GPMC_WHEEL_SOURCE", None)
            output = work / "modified-wheel"
            output.mkdir()
            subprocess.run(["maturin", "build", "--release", "--locked", "--offline",
                            "--features", "rawmocs-native", "--compatibility", "off",
                            "--interpreter", sys.executable, "--out", str(output)],
                           cwd=project, env=env, check=True, timeout=1200)
            require(digest(lock) == result["lock_sha256"], "build changed lock")
            wheels = list(output.glob("*.whl"))
            require(len(wheels) == 1 and MARKER in extension(wheels[0])[1],
                    "modified library not linked")
            (a.out / "original.log").write_bytes(run_api(a.wheel.resolve(), work, False))
            (a.out / "modified.log").write_bytes(run_api(wheels[0], work, True))
            result.update(status="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS",
                          modified_wheel_sha256=digest(wheels[0]),
                          modified_wheel_distributed=False)
        (a.out / "relink-witness.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
        names=["relink-witness.json"]
        if not a.prepare_only:
            names.extend(("original.log","modified.log"))
        (a.out/"SHA256SUMS").write_text("".join(digest(a.out/n)+"  "+n+"\n" for n in sorted(names)))
        print(result["status"], flush=True)


if __name__ == "__main__":
    main()
