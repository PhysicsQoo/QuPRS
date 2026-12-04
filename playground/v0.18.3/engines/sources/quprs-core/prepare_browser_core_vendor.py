#!/usr/bin/env python3
"""Reconstruct the shared offline Cargo vendor directory for QuPRS browser core.
Uses the exact native-source archive plus checksum-pinned browser .crate sources.
No compilation, network access, or modification of original archives.
"""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import tomllib
import zipfile

NATIVE="eabd5f9bd0df7a74bb91bb4ad72edb6cb9ca0f85a6b8fee62a5624ece4e953c1"
LOCK="5e00d37f8f54688f8d781c621378a3f42b203e48cdaea6e29c4eac5cf7a73af3"
SUPPLEMENT="2b26cc9d7b9396a47ec5a5fe4e6d6c4907f6aaa534179205d0796998f99e7404"

def require(ok,msg):
    if not ok:raise ValueError(msg)

def sha(b):return hashlib.sha256(b).hexdigest()

def file_sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def safe_members(members,prefix):
    names=[m.name for m in members]
    require(len(names)==len(set(names)),"duplicate archive path")
    for m in members:
        p=PurePosixPath(m.name)
        require((m.isfile() or m.isdir()) and not p.is_absolute() and ".." not in p.parts and p.parts[:len(prefix)]==prefix,"unsafe archive member "+m.name)

def assemble(native,supplement,lock,dest):
    require(file_sha(native)==NATIVE and file_sha(lock)==LOCK and file_sha(supplement)==SUPPLEMENT,"source identity")
    require(not dest.exists(),"destination already exists")
    dest.mkdir(parents=True)
    with tarfile.open(native,"r:gz") as t:
        ms=[m for m in t.getmembers() if m.name.startswith("native-source/vendor/")]
        safe_members(ms,("native-source","vendor"))
        t.extractall(dest,members=ms,filter="data")
    vendor=dest/"native-source/vendor"
    registry={(p["name"],p["version"]):p["checksum"] for p in tomllib.loads(lock.read_text())["package"] if p.get("source","").startswith("registry+")}
    expected={n+"-"+v+".crate":(n,v,h) for (n,v),h in registry.items() if not (vendor/(n+"-"+v)).is_dir()}
    with zipfile.ZipFile(supplement) as z:
        require(len(z.namelist())==len(set(z.namelist())) and set(z.namelist())==set(expected),"supplement inventory")
        for filename,(n,v,h) in sorted(expected.items()):
            b=z.read(filename);require(sha(b)==h,"official .crate digest "+filename)
            folder=n+"-"+v
            with tarfile.open(fileobj=io.BytesIO(b),mode="r:gz") as t:
                ms=t.getmembers();safe_members(ms,(folder,));t.extractall(vendor,filter="data")
            p=vendor/folder
            require(not (p/".cargo-checksum.json").exists(),"unexpected checksum file")
            files={f.relative_to(p).as_posix():file_sha(f) for f in p.rglob("*") if f.is_file()}
            (p/".cargo-checksum.json").write_text(json.dumps({"package":h,"files":files},sort_keys=True))
    for (n,v),h in registry.items():
        p=vendor/(n+"-"+v)
        cs=json.loads((p/".cargo-checksum.json").read_text())
        require(cs["package"]==h,"registry package identity "+p.name)
        require(not any(f.is_symlink() for f in p.rglob("*")),"vendor symlink "+p.name)
        actual={f.relative_to(p).as_posix():file_sha(f) for f in p.rglob("*") if f.is_file() and f.name!=".cargo-checksum.json"}
        require(actual==cs["files"],"vendor file digest "+p.name)
    print("BROWSER_OFFLINE_VENDOR_PASS",len(registry),"supplements",len(expected),flush=True)
    return vendor

if __name__=="__main__":
    require(len(sys.argv)==5,"usage: prepare_browser_core_vendor.py NATIVE.tar.gz SUPPLEMENT.zip Cargo.lock NEW_OUTPUT_DIR")
    print(assemble(*(Path(x).resolve() for x in sys.argv[1:])))
