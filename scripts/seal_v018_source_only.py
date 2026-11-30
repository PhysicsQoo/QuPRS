#!/usr/bin/env python3
"""Replace old QuPRS source in sealed source-only inputs with exact v0.18.0 source."""
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile

TREE="751768f295a7f7fae2861eb189cf384c5a1e5551"
HEAD="f7574458cf3f092c9d701171456f8aaef2b2316f"
PRODUCER="d4bec679099b7d38fcf1c8ec07d4237e0e3fba50"
OLD_TREE="6a051ee261211ceef1bcbc41d6d29939dccec734"
OLD_ARCHIVE="8625307fc94caeeae43da80f0049867b0831ce17212a3f2d35a2c56c2dc56175"
NEW_RUST="545f1ab51e0d8a41466fd71958ca57f3cdd4cee989e3a54024e95ad7d8b0bf71"
BINDING_ZIP="16afd1126a63bcd9e8fa75f074260d2f546566bb4658361f5ab899dd9938e1d3"


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(r):
    return (json.dumps(r,indent=2,sort_keys=True)+"\n").encode()


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    previous=inp/"source-only/quprs-source-only-candidate.tar.gz"
    require(sha(previous)==OLD_ARCHIVE,"historical archive mismatch")
    old=json.loads((inp/"source-only/source-only-manifest.json").read_text())
    r=json.loads((inp/"source/source-candidate.json").read_text())
    b=json.loads((inp/"binding/versioned-binding.json").read_text())
    require(old["tree"]==OLD_TREE and old["status"]=="SOURCE_ONLY_INPUTS_CANDIDATE_ONLY" and not old["errors"],"historical receipt")
    require(r["tree"]==TREE and r["revision"]==PRODUCER and r["status"]=="RUST_SOURCE_CANDIDATE_ONLY","versioned Rust receipt")
    require(b["tree"]==TREE and b["revision"]==HEAD and b["build_revision"]==PRODUCER and not b["errors"] and b["status"]=="VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY","binding receipt")
    require(len(b["wheels"])==4 and all(len(x["external_unchanged"])==5 and not x["external_changed"] for x in b["wheels"]),"external identity")
    new_rust=inp/"source"/r["archive"]["name"]
    require(sha(new_rust)==r["archive"]["sha256"]==b["rust_source_sha256"]==NEW_RUST,"versioned source digest")
    for row in b["wheels"]:
        wheel=inp/"binding"/row["platform"]/row["wheel"] if "wheel" in row else None
        if wheel is None:
            wheel,=(inp/"binding"/row["platform"]).glob("*.whl")
        require(sha(wheel)==row["staged_wheel_sha256"],"staged wheel hash mismatch")
    sources=dict(old["sources"])
    rust_paths=[p for p in sources if p.startswith("rust/")]
    require(len(rust_paths)==1 and "provenance/rust-receipt.json" in sources and "BUILD-INPUTS.md" in sources,"old source layout")
    rust_path=rust_paths[0]
    removed={rust_path,"provenance/rust-receipt.json","BUILD-INPUTS.md"}
    retained={p:h for p,h in sources.items() if p not in removed}
    replacement={
        "provenance/historical-source-only-manifest.json":encode(old),
        "provenance/rust-receipt.json":encode(r),
        "provenance/versioned-binding.json":encode(b),
        "BUILD-INPUTS.md":b"# QuPRS v0.18.0 source-only candidate\n\nUse the versioned Rust source archive and its included REBUILD.md, sealed sdist and Cargo vendor tree. External sources and historical recipes are retained from the prior source-only candidate because all 20 external binary members are byte-identical. Historical receipts retain their original tree identifiers. The final modified-library relink and applicable-license review remain separate mandatory gates. Not approved for redistribution.\n",
    }
    new_path="rust/"+r["archive"]["name"]
    require(new_path==rust_path,"Rust archive path mismatch")
    require(not set(replacement)&set(retained),"replacement collision")
    combined={**retained,**{p:digest(v) for p,v in replacement.items()},new_path:NEW_RUST}
    manifest={"schema":1,"status":"VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY","revision":HEAD,"build_revision":PRODUCER,"tree":TREE,
              "historical_source_tree":OLD_TREE,"historical_source_only_sha256":OLD_ARCHIVE,"versioned_binding_zip_sha256":BINDING_ZIP,
              "rust_source_sha256":NEW_RUST,"sources":combined,"external_exact_identity":20,
              "staged_wheels":{x["platform"]:x["staged_wheel_sha256"] for x in b["wheels"]},
              "distribution_authorized":False,"pending":["applicable licenses and complete corresponding-source/relink obligations","final release-owner approval and publication admission"]}
    data=encode(manifest)
    dest=out/"quprs-v0.18.0-source-only-candidate.tar.gz"
    def add_bytes(tf,name,content):
        info=tarfile.TarInfo(name)
        info.size=len(content)
        info.mode=0o644
        tf.addfile(info,io.BytesIO(content))
    with tarfile.open(previous,"r:gz") as src, dest.open("wb") as f, gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0,compresslevel=1) as gz, tarfile.open(fileobj=gz,mode="w|") as dst:
        members=src.getmembers()
        require(len(members)==len(sources)+1 and {m.name for m in members}==set(sources)|{"source-only-manifest.json"},"historical member inventory")
        for m in members:
            p=PurePosixPath(m.name)
            require(m.isfile() and not p.is_absolute() and ".." not in p.parts,"unsafe source member")
            if m.name in retained:
                stream=src.extractfile(m)
                require(hashlib.file_digest(stream,"sha256").hexdigest()==retained[m.name],"historical member digest")
                stream=src.extractfile(m)
                info=tarfile.TarInfo(m.name)
                info.size=m.size
                info.mode=0o644
                dst.addfile(info,stream)
        for name,content in sorted(replacement.items()):
            add_bytes(dst,name,content)
        info=tarfile.TarInfo(new_path)
        info.size=new_rust.stat().st_size
        info.mode=0o644
        with new_rust.open("rb") as stream:
            dst.addfile(info,stream)
        add_bytes(dst,"source-only-manifest.json",data)
    with tarfile.open(dest,"r:gz") as tf:
        require({m.name for m in tf.getmembers()}==set(combined)|{"source-only-manifest.json"},"final inventory")
        for name,h in combined.items():
            require(hashlib.file_digest(tf.extractfile(name),"sha256").hexdigest()==h,"final replay hash mismatch")
        require(tf.extractfile("source-only-manifest.json").read()==data,"manifest mismatch")
    (out/"versioned-source-only-manifest.json").write_bytes(data)
    (out/"SHA256SUMS").write_text(f"{sha(dest)}  {dest.name}\n")
    print(manifest["status"],"files",len(combined),"sha256",sha(dest),flush=True)


if __name__=="__main__":
    main()
