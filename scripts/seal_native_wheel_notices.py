#!/usr/bin/env python3
"""Bind registry license notices to exact candidate wheel bytes, without recompiling.

A receipt of this operation is not corresponding-source or distribution approval.
"""
import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import zipfile


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def safe(name):
    p = PurePosixPath(name)
    require(p.parts and not p.is_absolute() and ".." not in p.parts
            and not any(c in name for c in ("\\", "\r", "\n")), "unsafe path: " + name)


def write_member(z, name, data):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    z.writestr(info, data)


def unique_entries(z):
    names = [i.filename for i in z.infolist()]
    require(len(names) == len(set(names)), "duplicate zip member")
    for name in names:
        safe(name)
    return {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}


def prepare(source, output, tree):
    receipt = json.loads((source / "source-candidate.json").read_text())
    require(receipt["status"] == "RUST_SOURCE_CANDIDATE_ONLY" and receipt["tree"] == tree,
            "unexpected source candidate identity")
    name = receipt["archive"]["name"]
    require(Path(name).name == name, "invalid archive name")
    archive = source / name
    require(file_sha(archive) == receipt["archive"]["sha256"], "source archive hash mismatch")
    notices = {}
    with tarfile.open(archive, "r:gz") as tar:
        for row in tar:
            safe(row.name)
            p = PurePosixPath(row.name)
            if not row.isfile() or p.parts[:2] != ("native-source", "vendor"):
                continue
            if (not p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT", "AUTHORS"))
                    or p.suffix.lower() in (".rs", ".c", ".h", ".py")):
                continue
            rel = "third-party/registry/" + PurePosixPath(*p.parts[2:]).as_posix()
            require(rel not in notices, "duplicate notice " + rel)
            notices[rel] = tar.extractfile(row).read()
    for marker in ("gmp-mpfr-sys-1.7.1/LICENSE-LGPL.md", "rug-1.30.0/LICENSE-LGPL.md",
                   "gmp-6.3.0-c/COPYING.LESSERv3", "mpfr-4.2.2-c/COPYING.LESSER"):
        require(any(marker in n for n in notices), "missing license " + marker)
    manifest = {"schema": 1, "status": "REGISTRY_NOTICES_CANDIDATE_ONLY",
                "tree": tree, "source_archive_sha256": receipt["archive"]["sha256"],
                "lock_sha256": receipt["lock_sha256"], "rawmocs_version": receipt["rawmocs_version"],
                "notices": {n: sha(b) for n, b in sorted(notices.items())},
                "distribution_authorized": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as z:
        write_member(z, "manifest.json", json_bytes(manifest))
        for name, data in sorted(notices.items()):
            write_member(z, name, data)
    print("QUPRS_REGISTRY_NOTICE_PAYLOAD_PASS", len(notices), file_sha(output), flush=True)


def record_hash(data):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")


def check_record(entries, record):
    rows = list(csv.reader(io.StringIO(entries[record].decode())))
    require(all(len(row) == 3 for row in rows), "invalid RECORD")
    require(len(rows) == len(entries) and {r[0] for r in rows} == set(entries), "RECORD inventory mismatch")
    for name, digest, size in rows:
        if name == record:
            require(not digest and not size, "invalid RECORD self entry")
        else:
            require(digest == record_hash(entries[name]) and size == str(len(entries[name])),
                    "RECORD hash mismatch " + name)


def repack(wheel, payload, tree, out):
    with zipfile.ZipFile(payload) as z:
        notices = unique_entries(z)
    manifest = json.loads(notices.pop("manifest.json"))
    require(manifest["status"] == "REGISTRY_NOTICES_CANDIDATE_ONLY" and manifest["tree"] == tree
            and manifest["distribution_authorized"] is False, "notice payload identity mismatch")
    require(bool(notices) and {n: sha(b) for n, b in notices.items()} == manifest["notices"]
            and all(n.startswith("third-party/registry/") for n in notices), "notice inventory mismatch")
    original = file_sha(wheel)
    with zipfile.ZipFile(wheel) as z:
        entries = unique_entries(z)
        infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
    meta, = [n for n in entries if n.endswith(".dist-info/METADATA")]
    prefix = meta.removesuffix("METADATA")
    record = prefix + "RECORD"
    require(not any(n in entries for n in (record + ".jws", record + ".p7s")),
            "cannot repack signed wheel")
    check_record(entries, record)
    before = dict(entries)
    header, body = entries[meta].split(b"\n\n", 1)
    require(header.startswith(b"Metadata-Version: 2.4\n"), "expected Core Metadata 2.4")
    for rel, data in sorted(notices.items()):
        path = prefix + "licenses/" + rel
        require(path not in entries, "existing notice collision")
        entries[path] = data
        header += b"\nLicense-File: " + rel.encode("ascii")
    entries[meta] = header + b"\n\n" + body
    provenance = prefix + "quprs-registry-source.json"
    require(provenance not in entries, "existing provenance")
    entries[provenance] = json_bytes({"tree": tree, "source_archive_sha256": manifest["source_archive_sha256"],
                                    "notice_payload_sha256": file_sha(payload), "original_wheel_sha256": original,
                                    "rawmocs_version": manifest["rawmocs_version"]})
    rows = io.StringIO(newline="")
    writer = csv.writer(rows, lineterminator="\n")
    for name, data in sorted(entries.items()):
        if name != record:
            writer.writerow((name, record_hash(data), len(data)))
    writer.writerow((record, "", ""))
    entries[record] = rows.getvalue().encode()
    tmp = wheel.with_suffix(".whl.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for name, data in entries.items():
                if name in infos:
                    z.writestr(infos[name], data, compresslevel=1)
                else:
                    write_member(z, name, data)
        with zipfile.ZipFile(tmp) as z:
            after = unique_entries(z)
        check_record(after, record)
        require(after == entries, "repack member mismatch")
        require(all(after[n] == b for n, b in before.items() if n not in (meta, record)),
                "original wheel content changed")
        final_sha = file_sha(tmp)
        tmp.replace(wheel)
    finally:
        tmp.unlink(missing_ok=True)
    native = {n: sha(b) for n, b in before.items()
              if b[:4] == b"\x7fELF" or b[:4].hex() in
              {"feedface","feedfacf","cefaedfe","cffaedfe","cafebabe","bebafeca","cafebabf","bfbafeca"}}
    require(any("_pathsum_rust" in n for n in native), "missing native extension")
    receipt = {"schema": 1, "status": "REGISTRY_NOTICE_REPACK_PASS",
               "tree": tree, "wheel": wheel.name, "original_sha256": original, "sha256": final_sha,
               "source_archive_sha256": manifest["source_archive_sha256"], "notice_payload_sha256": file_sha(payload),
               "registry_notices": len(notices), "native_members": native, "distribution_authorized": False}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(json_bytes(receipt))
    print("QUPRS_REGISTRY_NOTICE_REPACK_PASS", wheel.name, len(notices), len(native), final_sha, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "repack"))
    p.add_argument("--source", type=Path)
    p.add_argument("--payload", type=Path, required=True)
    p.add_argument("--wheel-dir", type=Path)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--tree", default=None)
    a = p.parse_args()
    tree = a.tree or subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
    require(re.fullmatch("[a-f0-9]{40}", tree), "invalid tree")
    if a.mode == "prepare":
        prepare(a.source, a.payload, tree)
    else:
        wheels = list(a.wheel_dir.glob("*.whl"))
        require(len(wheels) == 1, "expected single wheel")
        repack(wheels[0], a.payload, tree, a.receipt)


if __name__ == "__main__":
    main()
