#!/usr/bin/env python3
"""Produce an immutable review request; never authorize or publish."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

TREE="751768f295a7f7fae2861eb189cf384c5a1e5551"
HEAD="f7574458cf3f092c9d701171456f8aaef2b2316f"
DEV="c40c70ac0f0f5614891adc299dd4b7d1e6884e59"
PRODUCER="d4bec679099b7d38fcf1c8ec07d4237e0e3fba50"
INPUTS={
"binding":(15354292652,"16afd1126a63bcd9e8fa75f074260d2f546566bb4658361f5ab899dd9938e1d3"),
"source":(15355220368,"d8a9e15ead218fc51239fd69444b88f10128ab34f5ab56948727bc491f8e79a0"),
"relink":(15354568205,"4599531b8bac0d186b78bc63911080fd271e1a96b1ae4e5c84544e9ce8a20844"),
"sdist":(15352022217,"ff5557cbd70786d3fe3ff5016a8324dd814eccf92d3ef4ca1317a0661765b37f"),
}
WHEELS={
"linux-x64":"56b64210aa2ba38174955102263edbf1aa8db5ef635b8bb1466cc195d23f5894",
"linux-arm64":"29d3d3153f8cebb3b811a00b07ff4851277b469eb3cadce1eda21bffecd4ce84",
"macos-intel":"32c22a6bb80a4f97ba4b64338e5c9e149db586c4170323a0aacca66871111531",
"macos-arm64":"7dba021e3da9b23a100f66f45c1864d7b2aa4d6d41d0659fec5fea963b6eb24b",
}
JOBS={
"linux-x64":141699759666,
"linux-arm64":141699759495,
"macos-intel":141699759624,
"macos-arm64":141699759653,
}


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def read_member(z,n):
    require(z.namelist().count(n)==1,"missing or duplicate "+n)
    return z.read(n)


def hash_member(z,n):
    require(z.namelist().count(n)==1,"missing or duplicate "+n)
    with z.open(n) as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    for label,(_,digest) in INPUTS.items():
        require(sha(inp/(label+".zip"))==digest,"input ZIP digest "+label)
    with zipfile.ZipFile(inp/"binding.zip") as z:
        b=json.loads(read_member(z,"versioned-binding.json"))
        require(b["tree"]==TREE and b["revision"]==HEAD and b["build_revision"]==PRODUCER and not b["errors"],"binding identity")
        require({r["platform"]:r["staged_wheel_sha256"] for r in b["wheels"]}==WHEELS,"wheel receipt inventory")
        wheels={}
        for platform,digest in WHEELS.items():
            name,=[n for n in z.namelist() if n.startswith(platform+"/") and n.endswith(".whl")]
            require(hash_member(z,name)==digest,"wheel digest "+platform)
            wheels[Path(name).name]={"platform":platform,"sha256":digest,"smoke_job_id":JOBS[platform]}
    with zipfile.ZipFile(inp/"source.zip") as z:
        s=json.loads(read_member(z,"versioned-source-only-manifest.json"))
        require(s["tree"]==TREE and s["revision"]==HEAD and s["build_revision"]==PRODUCER and s["staged_wheels"]==WHEELS,"source manifest")
        source_name="quprs-v0.18.0-source-only-candidate.tar.gz"
        source_sha=hash_member(z,source_name)
        require(source_sha=="7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8","source archive digest")
    with zipfile.ZipFile(inp/"relink.zip") as z:
        r=json.loads(read_member(z,"relink-witness.json"))
        require(r["tree"]==TREE and r["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and r["modified_wheel_distributed"] is False,"relink receipt")
        require(r["source_sha256"]==s["rust_source_sha256"] and r["original_wheel_sha256"]=="6ace32fee9d8032c71876be1b2fcb0240724121bbfc86498b6662e63801160f1","relink identity")
        require(b"QUPRS_RELINK_API_PASS" in read_member(z,"original.log") and b"QUPRS_RELINK_API_PASS" in read_member(z,"modified.log"),"runtime API logs")
    with zipfile.ZipFile(inp/"sdist.zip") as z:
        name,=[n for n in z.namelist() if n.endswith(".tar.gz")]
        require(Path(name).name=="quprs-0.18.0.tar.gz" and hash_member(z,name)==b["sdist_sha256"],"sdist digest")
        sdist={"name":Path(name).name,"sha256":b["sdist_sha256"]}
    receipt={"schema":1,"status":"RELEASE_REQUEST_CANDIDATE_ONLY","version":"0.18.0","revision":HEAD,
             "dev_revision":DEV,"producer_revision":PRODUCER,"engineering_tree":TREE,
             "producer_run":46365246538,"final_smoke_run":46374816733,"source_relink_run":46371684711,
             "inputs":{k:{"artifact_id":a,"zip_sha256":h} for k,(a,h) in INPUTS.items()},
             "wheels":wheels,"sdist":sdist,"source_archive":{"name":source_name,"sha256":source_sha},
             "relink_scope":"Linux x64 CP312 vendored MPFR only",
             "distribution_authorized":False,"publication_authorized":False,
             "required_before_publication":["applicable third-party license and complete corresponding-source/relink review",
                  "final source delivery location accessible to recipients",
                  "immutable publication workflow consumes these exact verified bytes rather than rebuilding",
                  "Rust crate publication dry-run and exact crate identity",
                  "approved main revision/tree and explicit owner approval"]}
    p=out/"v0.18.0-release-request-candidate.json"
    p.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    (out/"SHA256SUMS").write_text(f"{sha(p)}  {p.name}\n")
    print(receipt["status"],"wheels",len(wheels),"sdist",sdist["sha256"],"request_sha256",sha(p),flush=True)


if __name__=="__main__":
    main()
