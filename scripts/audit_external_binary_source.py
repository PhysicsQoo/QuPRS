#!/usr/bin/env python3
"""Verify source RPM / ELF correspondence and acquire exact static GCC source.
Never execute solver binaries or compile. An evidence pass is not legal approval.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO = "https://repo.almalinux.org/almalinux/"
KEYS = {"5E9B8F5617B5066CE92057C3488FCF7C3ABB34F8",
        "BC5EDD CADF502C077F1582882AE81E8ACED7258B".replace(" ", "")}
TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.PIPE, timeout=180).strip()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def fetch(url, path):
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "90", "-o", str(path), url], check=True)


def check_signature(path, db):
    result = run("rpmkeys", "--dbpath", str(db), "--checksig", "--verbose", str(path))
    require(bool(re.search(r"Signature.*: OK", result, re.I)) and
            not re.search(r"NOKEY|NOT OK|BAD|NOTTRUSTED", result, re.I), "RPM signature not verified")
    return result


def elf_identity(path, work):
    notes = run("readelf", "-n", str(path))
    ids = re.findall(r"Build ID: ([0-9a-f]+)", notes)
    require(len(ids) == 1, "expected one ELF build ID")
    section = work / "text.bin"
    copy = work / "objcopy-output.elf"
    # Use architecture-independent readelf section data instead of host-only objcopy.
    section_rows = run("readelf", "-SW", str(path))
    m = re.search(r"\[\s*\d+\]\s+\.text\s+\S+\s+[0-9a-fA-F]+\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)", section_rows)
    require(m is not None, "missing .text section")
    start, size = (int(x, 16) for x in m.groups())
    with path.open("rb") as f:
        f.seek(start)
        data = f.read(size)
    require(len(data) == size and size > 0, "invalid text section")
    return {"build_id": ids[0], "text_sha256": hashlib.sha256(data).hexdigest(), "text_size": size}


def main():
    inputs, out = (Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    r = json.loads((inputs / "external/source-candidate.json").read_text())
    require(r["tree"] == TREE and not r["errors"] and r["status"] == "EXTERNAL_SOURCE_CANDIDATE_ONLY", "wrong source receipt")
    result = {"schema": 1, "status": "SOURCE_AUDIT_INCOMPLETE", "tree": TREE,
              "distribution_authorized": False, "rpm": [], "gcc": {}, "errors": [],
              "pending": ["historical Homebrew bottle receipts",
                          "exact historical Ganak glibc and zlib package revisions",
                          "FLINT/zlib historical archive identity and all external notices",
                          "final release binding and owner review"]}
    def attempt(label, fn):
        try:
            fn()
            print("AUDIT_PASS", label, flush=True)
        except Exception as exc:
            result["errors"].append({"component": label, "error": str(exc)})
            print("AUDIT_INCOMPLETE", label, str(exc), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        db = work / "rpmdb"
        db.mkdir()
        key = out / "RPM-GPG-KEY-AlmaLinux"
        def setup_keys():
            fetch(REPO + "RPM-GPG-KEY-AlmaLinux", key)
            raw = run("gpg", "--batch", "--with-colons", "--show-keys", str(key))
            primary = []
            is_primary = False
            for line in raw.splitlines():
                fields = line.split(":")
                if fields[0] == "pub":
                    is_primary = True
                elif fields[0] == "sub":
                    is_primary = False
                elif fields[0] == "fpr" and is_primary:
                    primary.append(fields[9])
                    is_primary = False
            require(primary and set(primary) <= KEYS, "unexpected AlmaLinux primary signing key")
            run("rpmkeys", "--dbpath", str(db), "--import", str(key))
            result["alma_key_fingerprints"] = primary
        attempt("AlmaLinux signing keys", setup_keys)
        for platform, arch in [("linux-x64", "x86_64"), ("linux-arm64", "aarch64")]:
            wheel, = (inputs / platform).glob("*.whl")
            require(sha(wheel) == r["wheel_sha256"][platform], "wheel hash mismatch")
            with zipfile.ZipFile(wheel) as z:
                for package, base, version, lib in [
                    ("gmp", "gmp", "6.1.2-11.el8", "libgmp"),
                    ("gmp-c++", "gmp", "6.1.2-11.el8", "libgmpxx"),
                    ("mpfr", "mpfr", "3.1.6-1.el8", "libmpfr"),
                ]:
                    def check():
                        name = package + "-" + version + "." + arch + ".rpm"
                        binary = work / name
                        fetch(REPO + "8/BaseOS/" + arch + "/os/Packages/" + name, binary)
                        signature = check_signature(binary, db)
                        metadata = run("rpm", "-qp", "--qf", "%{NAME}|%{VERSION}-%{RELEASE}|%{ARCH}|%{SOURCERPM}|%{VENDOR}", str(binary))
                        expected = base + "-" + version + ".src.rpm"
                        require(metadata.split("|")[:4] == [package, version, arch, expected], "binary source RPM mismatch")
                        source = inputs / "external" / expected
                        row, = [x for x in r["downloads"] if x["name"] == expected]
                        require(sha(source) == row["sha256"], "source archive hash mismatch")
                        source_signature = check_signature(source, db)
                        folder = work / (package + "-" + arch)
                        folder.mkdir()
                        with subprocess.Popen(["rpm2cpio", str(binary)], stdout=subprocess.PIPE) as producer:
                            p = subprocess.run(["cpio", "-id", "--no-absolute-filenames"], cwd=folder, stdin=producer.stdout, capture_output=True)
                            producer.stdout.close()
                            require(p.returncode == producer.wait() == 0, "RPM extraction failed")
                        # RPM also ships FIPS HMAC metadata named libgmp.so.*.hmac.
                        # Only actual ELF payloads are library candidates.
                        members = []
                        for p in folder.rglob(lib + ".so.*"):
                            if p.is_file() and not p.is_symlink():
                                with p.open("rb") as candidate:
                                    if candidate.read(4) == b"\x7fELF":
                                        members.append(p)
                        require(bool(members), "no binary RPM library")
                        member, = [n for n in z.namelist() if n.split("/")[-1].startswith(lib + "-") and ".so." in n]
                        installed = folder / "wheel-library.so"
                        installed.write_bytes(z.read(member))
                        b = elf_identity(installed, folder)
                        candidates = [{"path": p.relative_to(folder).as_posix(),
                                       "sha256": sha(p), "identity": elf_identity(p, folder)}
                                      for p in sorted(members)]
                        matches = [row for row in candidates if row["identity"] == b]
                        require(len(matches) == 1, "expected exactly one RPM variant matching ELF build id/text")
                        a = matches[0]["identity"]
                        result["rpm"].append({"platform": platform, "package": package, "binary_rpm_sha256": sha(binary),
                                              "source": expected, "source_sha256": sha(source),
                                              "rpm_metadata": metadata, "binary_signature": signature,
                                              "source_signature": source_signature, "member": member,
                                              "member_sha256": sha(installed), "identity": a,
                                              "rpm_library": matches[0], "rpm_library_candidates": candidates})
                    attempt(platform + "/" + package, check)
    def gcc():
        folder = out / "gcc-13"
        folder.mkdir()
        version = "13.3.0-6ubuntu2~24.04.1"
        run("apt-get", "source", "--download-only", "gcc-13=" + version, cwd=folder)
        files = sorted(p for p in folder.iterdir() if p.is_file())
        require(len(files) >= 2 and any(p.suffix == ".dsc" for p in files), "incomplete GCC source")
        result["gcc"] = {"source": "gcc-13", "version": version,
                         "evidence": "both original Ganak ELF .comment strings",
                         "files": {p.name: sha(p) for p in files}}
    attempt("Ganak GCC source", gcc)
    if len(result["rpm"]) == 6 and result["gcc"] and not result["errors"]:
        result["status"] = "LINUX_RPM_AND_GCC_SOURCE_EVIDENCE_PASS"
    (out / "source-audit.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["status"], flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
