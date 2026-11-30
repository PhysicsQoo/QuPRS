#!/usr/bin/env python3
"""Bounded read-only review of existing source/notice delivery. No rebuild or approval."""
import email.parser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import zipfile

TREE="751768f295a7f7fae2861eb189cf384c5a1e5551"
SOURCE="7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8"
SOURCE_ZIP="d8a9e15ead218fc51239fd69444b88f10128ab34f5ab56948727bc491f8e79a0"
BINDING_ZIP="16afd1126a63bcd9e8fa75f074260d2f546566bb4658361f5ab899dd9938e1d3"
ROOT_LICENSES={
 "PhysicsQoo/GPMC":("LICENSE.md","7d9950c527f21e3cb6dc183c29d93f33470f8dfd"),
 "meelgroup/ganak":("LICENSE.txt","bd0fd659367922355a61aed8d7f8da85c2cf3323"),
 "meelgroup/arjun":("LICENSE","aacdce47a49b5dfdd7f795f0f83da670d5bfbb96"),
 "msoos/cryptominisat":("LICENSE.txt","87d655cc51a25d8eb088dddda6ebba638b3e9c6a"),
 "meelgroup/ApproxMC":("LICENSE","35f2c7447a9b090f21e7c4720a255e6da83d98fb"),
 "meelgroup/treedecomp":("LICENSE.txt","fa445362cfb8a822f2a48097dbcd605693d8f061"),
 "meelgroup/cadiback":("LICENSE","d6c599b5f16dedf5a6e9fee0fc4f910c28c87bb9"),
 "meelgroup/cadical":("LICENSE","014079db683e9cd032a03c320df86a42ffed9ed4"),
 "meelgroup/SBVA":("LICENSE","6b3c643fd082ddd08c20c36cc4a646e1b5b1864b"),
}
PLATFORMS={"linux-x64","linux-arm64","macos-intel","macos-arm64"}

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def file_sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def gitblob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()

def main():
    inp,out=map(Path,sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    require(file_sha(inp/"source.zip")==SOURCE_ZIP and file_sha(inp/"binding.zip")==BINDING_ZIP,"outer ZIP identity")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"source.tar.gz"
        with zipfile.ZipFile(inp/"source.zip") as z:
            m=json.loads(z.read("versioned-source-only-manifest.json"))
            with z.open("quprs-v0.18.0-source-only-candidate.tar.gz") as src,path.open("wb") as dst:
                shutil.copyfileobj(src,dst)
        require(file_sha(path)==SOURCE and m["tree"]==TREE and m["distribution_authorized"] is False,"source identity")
        with tarfile.open(path,"r:gz") as t:
            require(json.loads(t.extractfile("source-only-manifest.json").read())==m,"inner manifest mismatch")
            members=t.getmembers()
            names=[n.name for n in members]
            require(len(names)==len(set(names)) and set(names)==set(m["sources"])|{"source-only-manifest.json"},"source inventory")
            for n in members:
                require(n.isfile() and not PurePosixPath(n.name).is_absolute() and ".." not in PurePosixPath(n.name).parts,"unsafe source member")
                if n.name in m["sources"]:
                    with t.extractfile(n) as stream:
                        require(hashlib.file_digest(stream,"sha256").hexdigest()==m["sources"][n.name],"source member digest "+n.name)
            print("SOURCE_MEMBER_DIGESTS_PASS",len(m["sources"]),flush=True)
            er=json.load(t.extractfile("provenance/external-receipt.json"))
            source_notices={p.split("/")[-1] for p,h in m["sources"].items() if p.startswith("notices/") and p.split("/")[-1]==h}
            roots=[]
            for row in er["repos"]:
                repo=row["repository"]
                expected,blob=ROOT_LICENSES[repo]
                member="external/"+row["archive"]
                require(m["sources"][member]==row["sha256"],"source archive manifest mismatch")
                data=t.extractfile(member).read()
                require(sha(data)==row["sha256"],"source archive digest")
                with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as sub:
                    root=repo.split("/")[-1]+"/"
                    license_data=sub.extractfile(root+expected).read()
                    require(gitblob(license_data)==blob,"root license blob mismatch "+repo)
                    recipes={}
                    for n in [".github/workflows/release.yml",".github/workflows/native-release.yml","CMakeLists.txt","Makefile","configure.ac","meson.build","CMakePresets.json"]:
                        try:
                            f=sub.getmember(root+n)
                        except KeyError:
                            continue
                        if f.isfile():
                            recipes[n]=sha(sub.extractfile(f).read())
                    nested=[]
                    for n in sub.getmembers():
                        if n.isfile() and n.name.startswith(root) and PurePosixPath(n.name).name.upper().startswith(("LICENSE","COPYING","COPYRIGHT","NOTICE")) and n.name!=root+expected:
                            digest=sha(sub.extractfile(n).read())
                            nested.append({"path":n.name[len(root):],"sha256":digest,"in_source_notice_payload":digest in source_notices})
                    nested.sort(key=lambda n:n["path"])
                roots.append({"repository":repo,"revision":row["revision"],"archive":member,"archive_sha256":row["sha256"],
                              "root_license":expected,"git_blob":blob,"license_sha256":sha(license_data),"exact_notice_in_source_bundle":sha(license_data) in source_notices,
                              "build_recipes":recipes,"additional_notices":nested})
            require(len(roots)==len(ROOT_LICENSES)==9 and {r["repository"] for r in roots}==set(ROOT_LICENSES),"root source set")
            # Preserve explicit source recipe paths; no inference of actual link/rebuild success.
            system_inputs=sorted(p for p in m["sources"] if p.startswith(("ubuntu/","homebrew/")) or p.startswith("external/") and not any(p==r["archive"] for r in roots))
        with zipfile.ZipFile(inp/"binding.zip") as z:
            b=json.loads(z.read("versioned-binding.json"))
            require(b["tree"]==TREE and not b["errors"] and len(b["wheels"])==4,"binding identity")
            wheels={}
            for row in b["wheels"]:
                platform=row["platform"]
                name,=[n for n in z.namelist() if n.startswith(platform+"/") and n.endswith(".whl")]
                data=z.read(name)
                require(sha(data)==row["staged_wheel_sha256"]==m["staged_wheels"][platform],"staged wheel identity")
                with zipfile.ZipFile(io.BytesIO(data)) as whl:
                    metadata,=[n for n in whl.namelist() if n.endswith(".dist-info/METADATA")]
                    prefix=metadata.removesuffix("METADATA")+"licenses/"
                    meta=email.parser.BytesParser().parsebytes(whl.read(metadata))
                    declared=meta.get_all("License-File",[])
                    require(len(declared)==len(set(declared)),"duplicate license declarations")
                    hashes={sha(whl.read(prefix+n)) for n in declared}
                    wheels[platform]={"sha256":sha(data),"declared_license_count":len(declared),
                                      "exact_root_license_coverage":{r["repository"]:r["license_sha256"] in hashes for r in roots},
                                      "nested_notice_coverage":[{"repository":r["repository"],"path":n["path"],"sha256":n["sha256"],"declared_exact_match":n["sha256"] in hashes} for r in roots for n in r["additional_notices"]]}
            require(set(wheels)==PLATFORMS,"wheel platform set")
        missing=[{"platform":p,"repository":repo} for p,row in wheels.items() for repo,ok in row["exact_root_license_coverage"].items() if not ok]
        nested_missing=[{"platform":p,**n} for p,row in wheels.items() for n in row["nested_notice_coverage"] if not n["declared_exact_match"]]
        nested_count=sum(len(r["additional_notices"]) for r in roots)
        receipt={"status":"SOURCE_DELIVERY_REVIEW_ONLY","tree":TREE,"source_sha256":SOURCE,
                 "root_sources":roots,"system_source_inputs":system_inputs,"wheels":wheels,
                 "missing_exact_root_notice_matches":missing,"nested_notice_candidates":nested_count,"missing_exact_nested_notice_candidates":nested_missing,"source_members_verified":len(m["sources"]),"distribution_authorized":False,"publication_authorized":False,
                 "third_party_executables_modified":False,"third_party_rebuilds":0,
                 "remaining":["review applicable nested source notices and actual linked components",
                  "confirm complete corresponding source and usable relink route for external static dependencies; root license matches alone do not prove this",
                  "owner-approved durable public source delivery and anonymous SHA256 readback"]}
        (out/"source-delivery-review.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
        print("SOURCE_DELIVERY_REVIEW_ONLY","root_sources",len(roots),"root_notice_matches",36-len(missing),"missing",len(missing),"system_inputs",len(system_inputs),flush=True)
        print("NESTED_NOTICE_CANDIDATES",nested_count,"platform_matches",4*nested_count-len(nested_missing),"unmatched_candidates",len(nested_missing),flush=True)
        for item in nested_missing:
            print("NESTED_NOTICE_REVIEW",item["platform"],item["repository"],item["path"],item["sha256"],flush=True)
        for item in missing:
            print("MISSING_EXACT_ROOT_NOTICE",item["platform"],item["repository"],flush=True)
        for row in roots:
            print("SOURCE_RECIPE_MAP",row["repository"],",".join(row["build_recipes"]),flush=True)

if __name__=="__main__":
    main()
