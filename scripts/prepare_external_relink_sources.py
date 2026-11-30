#!/usr/bin/env python3
"""Reconstruct the pinned source-only solver trees without any network access.
No compilation. Preserve all original upstream files, including license texts.
"""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile

SOURCE="a57b57ae068f214966f380592bf06f3082dae7994b4ffc095bb15a8b883ac767"
TREE="d497cf6da60237b76cf3a1ea95968abe9117a3ce"
NAMES={"PhysicsQoo/GPMC":"gpmc","meelgroup/ganak":"ganak","meelgroup/arjun":"arjun",
 "msoos/cryptominisat":"cryptominisat","meelgroup/ApproxMC":"approxmc","meelgroup/treedecomp":"treedecomp",
 "meelgroup/cadiback":"cadiback","meelgroup/cadical":"cadical","meelgroup/SBVA":"sbva"}
OVERRIDES={"CADICAL":"cadical","CADIBACK":"cadiback","CRYPTOMINISAT5":"cryptominisat","SBVA":"sbva",
 "ARJUN":"arjun","APPROXMC":"approxmc","TREEDECOMP":"treedecomp"}

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def safe(n):
    p=PurePosixPath(n)
    require(p.parts and not p.is_absolute() and ".." not in p.parts and ".git" not in p.parts and "\\" not in n,"unsafe archive path "+n)
    return p

def unpack(blob,dest,prefix):
    dest.mkdir(parents=True,exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob),mode="r:gz") as t:
        ms=t.getmembers()
        require(len({n.name for n in ms})==len(ms),"duplicate nested source member")
        for n in ms:
            p=safe(n.name)
            require(p.parts[0]==prefix and (n.isfile() or n.isdir() or n.issym()),"unexpected nested source type "+n.name)
            if len(p.parts)==1:
                require(n.isdir(),"source root not directory")
                continue
            n.name=PurePosixPath(*p.parts[1:]).as_posix()
            t.extract(n,dest,filter="data")
    return dest

def prepare(archive,dest):
    require(file_sha(archive)==SOURCE,"source archive digest")
    require(not dest.exists(),"destination already exists")
    dest.mkdir(parents=True)
    with tarfile.open(archive,"r:gz") as t:
        m=json.load(t.extractfile("source-only-manifest.json"))
        require(m["tree"]==TREE and m["distribution_authorized"] is False and len(m["sources"])==143,"source manifest")
        def member(n):
            safe(n)
            b=t.extractfile(n).read()
            require(sha(b)==m["sources"][n],"member SHA "+n)
            return b
        history=json.loads(member("provenance/historical-source-only-manifest.json"))
        receipt=json.loads(member("provenance/external-receipt.json"))
        require({r["repository"] for r in receipt["repos"]}==set(NAMES),"source repo inventory")
        for r in receipt["repos"]:
            p="external/"+r["archive"]
            b=member(p)
            require(sha(b)==r["sha256"],"upstream archive digest")
            unpack(b,dest/"solvers"/NAMES[r["repository"]],r["repository"].split("/")[-1])
        require(len(history["gitlinks"])==13,"gitlink inventory")
        for r in history["gitlinks"]:
            require(r["status"]=="COLLECTED" and not r["nested_gitlinks"],"unresolved recursive gitlink "+r["path"])
            p=dest/"solvers"/NAMES[r["parent"]]/safe(r["path"])
            require(not p.exists() or p.is_dir() and not any(p.iterdir()),"unexpected existing gitlink "+r["path"])
            b=member(r["archive"])
            require(sha(b)==r["sha256"],"gitlink archive digest")
            unpack(b,p,"source")
        for n in m["sources"]:
            if n.startswith(("external/","ubuntu/","homebrew/")) and n not in {"external/"+r["archive"] for r in receipt["repos"]}:
                p=dest/"library-inputs"/safe(n)
                p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(member(n))
        # Preserve deduplicated verbatim notices as well as upstream source-tree texts.
        for n in m["sources"]:
            if n.startswith("notices/"):
                p=dest/safe(n);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(member(n))
    for name in NAMES.values():require((dest/"solvers"/name/"CMakeLists.txt").is_file(),"missing CMake source "+name)
    script=dest/"ganak-local-dependencies.cmake"
    script.write_text("# Absolute paths generated from this source tree. No moving Git refs.\n"+
       'set(FETCHCONTENT_FULLY_DISCONNECTED ON CACHE BOOL "" FORCE)\n'+
       "\n".join('set(FETCHCONTENT_SOURCE_DIR_'+k+' "'+(dest/"solvers"/v).as_posix()+'" CACHE PATH "" FORCE)' for k,v in sorted(OVERRIDES.items()))+"\n")
    print("EXTERNAL_SOURCE_RECONSTRUCTION_PASS",len(NAMES),"gitlinks",len(history["gitlinks"]),flush=True)
    return {"repos":receipt["repos"],"gitlinks":history["gitlinks"],"source_sha256":SOURCE,"tree":TREE,"local_cmake":script.name}

if __name__=="__main__":
    require(len(sys.argv)==3,"usage: prepare_external_relink_sources.py SOURCE.tar.gz NEW_OUTPUT")
    print(json.dumps(prepare(*(Path(x).resolve() for x in sys.argv[1:])),indent=2))
