#!/usr/bin/env python3
"""Acquire authenticated historical Ubuntu source candidates; not static identity proof."""
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import tempfile
import sys

TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"
SNAPSHOT = "20261009T220000Z"
GLIBC_VERSION = "2.39-0ubuntu8.9"


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.STDOUT, timeout=240)


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    config = out / "snapshot.list"
    config.write_text("".join(
        f"deb-src [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://snapshot.ubuntu.com/ubuntu/{SNAPSHOT}/ {suite} main\n"
        for suite in ("noble", "noble-updates", "noble-security")))
    # Keep root-owned APT partial/ and lock outside the evidence upload tree.
    lists = Path(tempfile.mkdtemp(prefix="quprs-apt-lists-"))
    opts = ["-o", f"Dir::Etc::sourcelist={config}", "-o", "Dir::Etc::sourceparts=-",
            "-o", f"Dir::State::lists={lists}", "-o", "Acquire::Check-Valid-Until=false",
            "-o", "Acquire::Retries=1", "-o", "Acquire::https::Timeout=45",
            "-o", "APT::Get::AllowUnauthenticated=false"]
    result = {"tree": TREE, "snapshot": SNAPSHOT, "status": "HISTORICAL_UBUNTU_SOURCE_INCOMPLETE",
              "distribution_authorized": False, "static_binary_identity_verified": False,
              "sources": [], "errors": [],
              "evidence": {"ganak_jobs": [114048614787,114048614839],
                           "glibc": "both original build logs show libc-bin 2.39-0ubuntu8.9 trigger; libc.a identity not established",
                           "zlib": "both logs link static libz.a and CMake reports 1.3; exact installed package revision not logged"}}
    try:
        update = run("sudo", "apt-get", *opts, "update", "-o", "APT::Update::Error-Mode=any")
        (out / "apt-update.log").write_text(update)
        if "NO_PUBKEY" in update or "not signed" in update:
            raise ValueError("snapshot signature unavailable")
        for name in ("glibc", "zlib"):
            records = run("apt-cache", *opts, "showsrc", name)
            (out / (name+"-sources-index.txt")).write_text(records)
            versions = sorted(set(line.split(": ", 1)[1] for line in records.splitlines() if line.startswith("Version: ")))
            if name == "glibc":
                if GLIBC_VERSION not in versions:
                    raise ValueError("logged glibc version absent from snapshot")
                selected = [GLIBC_VERSION]
            else:
                selected = [v for v in versions if v.startswith(("1:1.3.dfsg", "1:1.3-", "1.3.dfsg", "1.3-"))]
                if not selected:
                    raise ValueError("no zlib 1.3 source candidates")
            for i, version in enumerate(selected):
                dest = out / (name+"-"+str(i))
                dest.mkdir()
                log = run("apt-get", *opts, "source", "--download-only", name+"="+version, cwd=dest)
                (dest/"download.log").write_text(log)
                files = {p.name:sha(p) for p in sorted(dest.iterdir()) if p.is_file()}
                if not any(k.endswith(".dsc") for k in files) or not any(".orig.tar" in k for k in files):
                    raise ValueError("source archive incomplete: "+name)
                result["sources"].append({"package":name,"version":version,"files":files,
                    "directory":dest.name,"candidate_versions":versions,
                    "installed_static_identity_verified":False})
                print("HISTORICAL_SOURCE_CANDIDATE",name,version,flush=True)
        result["status"]="HISTORICAL_UBUNTU_SOURCE_CANDIDATES_ONLY"
    except Exception as exc:
        result["errors"].append(str(exc))
        if isinstance(exc, subprocess.CalledProcessError):
            (out/"failed-command.log").write_text(exc.output or "")
        print("SOURCE_INCOMPLETE",str(exc),flush=True)
    finally:
        signed = out / "signed-indices"
        signed.mkdir(exist_ok=True)
        for p in sorted(lists.iterdir()):
            if p.is_file() and p.name.endswith("InRelease"):
                shutil.copyfile(p, signed / p.name)
        result["signed_index_files"] = {p.name: sha(p) for p in sorted(signed.iterdir()) if p.is_file()}
        if result["status"] == "HISTORICAL_UBUNTU_SOURCE_CANDIDATES_ONLY" and not result["signed_index_files"]:
            result["status"] = "HISTORICAL_UBUNTU_SOURCE_INCOMPLETE"
            result["errors"].append("no signed InRelease index preserved")
        (out/"ubuntu-source-receipt.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result["status"],flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
