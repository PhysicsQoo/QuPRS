#!/usr/bin/env python3
"""Consolidate candidate notices and historical recipe evidence; never approve distribution."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile

TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"
FORMULAS = [
    ("gmp", "470121a3f3721a214215a0561d76dc62da29deb6", "e8314501a67f3fcb9d1196e687055e67c00e28ea"),
    ("mpfr", "8b189337ff3f33368c0d3b7a373d2c739103dcc8", "305f4a7c802f616f87cd7b4533bce842cb76582e"),
    ("zlib", "7f13d0bd999f9330dc37077cfab6ce1b3a4ed741", "20d1032b3d07a6bddd0fb6869bf76ebf57340415"),
]
NOTICE = re.compile(r"^(licen[cs]e|copying|copyright|notice|authors|legal|patents|third[-_ ]party)([._ -].*|$)", re.I)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked(root, rel, digest):
    path = (root / rel).resolve()
    require(path.is_relative_to(root) and path.is_file(), "missing or unsafe source: " + rel)
    require(sha(path) == digest, "source hash mismatch: " + rel)
    return path


def main():
    inputs, out = (Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    root, audit = inputs / "external", inputs / "prior"
    r = json.loads((root / "source-candidate.json").read_text())
    a = json.loads((audit / "source-audit.json").read_text())
    require(r["tree"] == a["tree"] == TREE, "candidate tree mismatch")
    require(r["status"] == "EXTERNAL_SOURCE_CANDIDATE_ONLY" and not r["errors"], "source collection incomplete")
    require(a["status"] == "LINUX_RPM_AND_GCC_SOURCE_EVIDENCE_PASS" and len(a["rpm"]) == 6 and not a["errors"], "prior audit incomplete")
    paths = {}
    for row in r["repos"]:
        paths[row["archive"]] = checked(root, row["archive"], row["sha256"])
    for row in r["downloads"]:
        paths[row["name"]] = checked(root, row["name"], row["sha256"])
    for row in r["ubuntu_sources"]:
        name = "ubuntu-" + row["spec"].split("=")[0]
        for filename, digest in row["files"].items():
            rel = name + "/" + filename
            paths[rel] = checked(root, rel, digest)
    for row in a["rpm"]:
        checked(root, row["source"], row["source_sha256"])
    for name, digest in a["gcc"]["files"].items():
        checked(audit, "gcc-13/" + name, digest)
    result = {"status": "NOTICE_AND_RECIPE_CANDIDATE_ONLY", "tree": TREE,
              "distribution_authorized": False, "wheel_sha256": r["wheel_sha256"],
              "source_receipt_sha256": sha(root / "source-candidate.json"),
              "prior_audit_receipt_sha256": sha(audit / "source-audit.json"),
              "verified_source_files": {name: sha(p) for name, p in sorted(paths.items())},
              "formulas": [], "notices": [], "archive_coverage": [],
              "pending": ["actual historical installed Homebrew bottle identity and Intel GMP older bottle",
                          "exact historical Linux glibc/zlib revision and static binary linkage",
                          "FLINT/zlib original archive digest or signature identity",
                          "nested distro/toolchain notices, build-required gitlinks and transitive licensing",
                          "final corresponding-source archive and exact publication binding"]}
    recipes = out / "historical-formulas"
    recipes.mkdir(exist_ok=True)
    for name, revision, blob in FORMULAS:
        dest = recipes / (name + ".rb")
        url = f"https://raw.githubusercontent.com/Homebrew/homebrew-core/{revision}/Formula/{name[0]}/{name}.rb"
        subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "60", "-o", str(dest), url], check=True)
        data = dest.read_bytes()
        actual = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        require(actual == blob, "historical formula blob mismatch")
        text = data.decode("utf-8")
        result["formulas"].append({"name": name, "revision": revision, "git_blob": blob,
            "sha256": sha(dest), "upstream_source_url": re.search(r'^\s*url "([^"]+)"', text, re.M).group(1),
            "upstream_source_sha256": re.search(r'^\s*sha256 "([0-9a-f]{64})"', text, re.M).group(1),
            "bottle_identity_verified": False})
    # Copy only regular, bounded notice bytes into generated names. No archive extraction.
    for name, p in sorted(paths.items()):
        if not name.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tgz")):
            result["archive_coverage"].append({"source": name, "status": "NOT_INSPECTED_NON_TAR"})
            continue
        count = 0
        with tarfile.open(p, "r:*") as tf:
            for member in tf:
                if not member.isfile() or not NOTICE.match(PurePosixPath(member.name).name):
                    continue
                require(member.size <= 8 * 1024 * 1024, "oversize notice: " + member.name)
                f = tf.extractfile(member)
                require(f is not None, "unreadable notice")
                data = f.read()
                require(len(data) == member.size, "truncated notice")
                digest = hashlib.sha256(data).hexdigest()
                dest = out / "notices" / digest
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(data)
                result["notices"].append({"source": name, "member": member.name,
                                          "sha256": digest, "file": "notices/" + digest})
                count += 1
        result["archive_coverage"].append({"source": name, "notice_count": count,
                                          "status": "CANDIDATE_INVENTORY_ONLY"})
    require(result["notices"], "empty notice inventory")
    result["historical_log_evidence"] = {
        "ganak_run": 37997932960, "macos_jobs": [114048614493, 114048614875],
        "linux_jobs": [114048614787, 114048614839],
        "macos_zlib": "original logs built 1.3.1 and linked /usr/local/lib/libz.a; CMake header version 1.2.12; historical Homebrew formula 1.3.2 is NOT corresponding evidence",
        "macos_gmp_mpfr": "already installed 6.3.0/4.2.2; recipe snapshot not installed bottle receipt",
        "linux_zlib": "1.3 static library, exact package revision not logged"}
    (out / "consolidation-receipt.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result["status"], "verified source files", len(paths), "notice candidates", len(result["notices"]), flush=True)


if __name__ == "__main__":
    main()
