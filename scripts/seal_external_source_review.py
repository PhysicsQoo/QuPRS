#!/usr/bin/env python3
"""Assemble a review-only immutable source/evidence bundle. Never publish."""
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import zipfile

TREE="6a051ee261211ceef1bcbc41d6d29939dccec734"
REVISION="6c701e068bd0432fbe77175115d0b40b45e2b316"
INPUTS={
    "rust":(15338704473,"691207be931fe004e933cbd2aa5e3cb7acfa60c130bda61c50ed691136a07480"),
    "external":(15341209642,"96b2d629cc410b79cc5b7822e42ec6f70c301c0e8e591d077d9d6558e90ee34a"),
    "rpm-gcc":(15342990216,"c5bab3a4c9c1c9d5a77f6748e077fa9cde5763fa81da7d7d98554d7745b273b9"),
    "notice-recipe":(15344214932,"7fbe4756085666f6f4f2c4220c7338c6f94cf44cf144f6896b69483e1f42102d"),
    "mac-dynamic":(15344384200,"1f60663de0027239bd4e28aea58f0800ee3c7b123c9d1c7f2cd8b90566833fea"),
    "ubuntu":(15346130244,"26f997c1a20cdd2900a49f1e135cdd167c522a8dfd9b170e2f57598b4044eb99"),
    "linux-x64":(15346495154,"c414af7f75fa47d42d5e6040beeb3200d859edbe8361b0141c7577f5befc278e"),
    "linux-arm64":(15347125578,"56655542c30ee37b33457fa67db32a124c54b2bb7fec9a0186163b8712f2d443"),
    "mac-static":(15347096299,"49d27b7bb8172dd11ef920284250b47cc9586b9ffaf718a797c5b2da142b7ad0"),
    "relink":(15341211843,"69ea5738a80bdfb3defc9f33c7b75e20a1cb002bee51dd64274dd4efdd3124d1"),
}
RECEIPTS={
    "rust":("source-candidate.json","RUST_SOURCE_CANDIDATE_ONLY"),
    "external":("source-candidate.json","EXTERNAL_SOURCE_CANDIDATE_ONLY"),
    "rpm-gcc":("source-audit.json","LINUX_RPM_AND_GCC_SOURCE_EVIDENCE_PASS"),
    "notice-recipe":("consolidation-receipt.json","NOTICE_AND_RECIPE_CANDIDATE_ONLY"),
    "mac-dynamic":("macos-bottle-receipt.json","MACOS_DYNAMIC_BOTTLE_IDENTITY_PASS"),
    "ubuntu":("ubuntu-source-receipt.json","HISTORICAL_UBUNTU_SOURCE_CANDIDATES_ONLY"),
    "linux-x64":("static-witness.json","STATIC_WITNESS_CANDIDATE_ONLY"),
    "linux-arm64":("static-witness.json","STATIC_WITNESS_CANDIDATE_ONLY"),
    "mac-static":("macos-static-witness.json","MACOS_STATIC_WITNESS_CANDIDATE_ONLY"),
}
WHEELS={
    "linux-x64":"3c5d2f45a7004465f5c8dade599efcc554cd890f2f8f8906856a058d5f39ed1c",
    "linux-arm64":"81349651ad4304893ac2714b7b29fad44e364266f566160a2a83a456a6fa4ebd",
    "macos-arm64":"5380c061da4fb8e413fa0fe8d1d1a7ec3587f4d0198807a5a8d979beda8a62f7",
    "macos-intel":"f0e9315162f70093c894af13162bfe5e56fb8792241b1bdec63bbbdcea5d98c0",
}


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def safe(name):
    p=PurePosixPath(name)
    require(p.parts and not p.is_absolute() and ".." not in p.parts and not any(c in name for c in ("\\","\n","\r")),"unsafe path")
    return p


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    receipts={}
    rows={}
    for label,(artifact,digest) in INPUTS.items():
        path=inp/(label+".zip")
        require(sha(path)==digest,"artifact digest mismatch: "+label)
        with zipfile.ZipFile(path) as z:
            names=[i.filename for i in z.infolist()]
            require(len(names)==len(set(names)),"duplicate zip members: "+label)
            for name in names:
                safe(name)
            require(z.testzip() is None,"CRC failure: "+label)
            if label in RECEIPTS:
                name,status=RECEIPTS[label]
                r=json.loads(z.read(name))
                require(r["tree"]==TREE and r["status"]==status and not r.get("errors"),"receipt identity/status mismatch: "+label)
                require(r.get("distribution_authorized",False) is False,"unexpected authorization")
                receipts[label]=r
            rows[label]={"artifact":artifact,"zip_sha256":digest,"size":path.stat().st_size,
                         "members":len([i for i in z.infolist() if not i.is_dir()])}
        print("INPUT_VERIFIED",label,artifact,flush=True)
    require(receipts["external"]["wheel_sha256"]==WHEELS,"external wheel binding mismatch")
    require(receipts["notice-recipe"]["wheel_sha256"]==WHEELS,"notice wheel binding mismatch")
    require(len(receipts["rpm-gcc"]["rpm"])==6,"incomplete RPM receipt")
    require(len([r for r in receipts["mac-dynamic"]["rows"] if r["match"]])==4,"dynamic matches incomplete")
    require(receipts["linux-x64"]["zlib_candidate_exclusive_witness_counts"]==[0,2],"x64 discriminating evidence mismatch")
    require(receipts["linux-arm64"]["zlib_candidate_exclusive_witness_counts"]==[0,3],"arm64 discriminating evidence mismatch")
    require(len(receipts["mac-static"]["rows"])==11,"mac static witness inventory mismatch")
    # Keep original ZIPs verbatim: no source mutation, no new archive extraction.
    # The outer archive is deterministic and independently re-readable.
    manifest={"schema":1,"status":"SOURCE_REVIEW_BUNDLE_CANDIDATE_ONLY","revision":REVISION,"tree":TREE,
              "wheel_sha256":WHEELS,"inputs":rows,"distribution_authorized":False,
              "candidate_notices":{"external":len(receipts["notice-recipe"]["notices"]),
                                   "ubuntu":len(receipts["linux-x64"]["source_notices"]),
                                   "mac_bottle_including_receipts":len(receipts["mac-static"]["notices"])},
              "open":["FLINT/zlib original archive identity and build-required gitlinks",
                      "nested distro/toolchain notices and transitive license review",
                      "static function witnesses are not full archive identity",
                      "GPMC linkage scope, complete corresponding-source/rebuild contract",
                      "final versioned wheel metadata/notice admission and owner approval"]}
    manifest_bytes=(json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode()
    (out/"source-review-manifest.json").write_bytes(manifest_bytes)
    dest=out/"quprs-v018-source-review-candidate.tar.gz"
    with dest.open("wb") as f,gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0,compresslevel=1) as gz,tarfile.open(fileobj=gz,mode="w|") as tar:
        for label in sorted(INPUTS):
            path=inp/(label+".zip")
            info=tarfile.TarInfo("inputs/"+label+".zip")
            info.size=path.stat().st_size
            info.mode=0o644
            with path.open("rb") as source:
                tar.addfile(info,source)
        import io
        info=tarfile.TarInfo("source-review-manifest.json")
        info.size=len(manifest_bytes)
        info.mode=0o644
        tar.addfile(info,io.BytesIO(manifest_bytes))
    with tarfile.open(dest,"r:gz") as tar:
        for label,(_,digest) in INPUTS.items():
            f=tar.extractfile("inputs/"+label+".zip")
            require(hashlib.file_digest(f,"sha256").hexdigest()==digest,"bundle replay digest mismatch")
        require(tar.extractfile("source-review-manifest.json").read()==manifest_bytes,"manifest replay mismatch")
    (out/"SHA256SUMS").write_text("".join(f"{sha(p)}  {p.name}\n" for p in [dest,out/"source-review-manifest.json"]))
    print(manifest["status"],"inputs",len(INPUTS),"bundle_sha256",sha(dest),flush=True)


if __name__=="__main__":
    main()
