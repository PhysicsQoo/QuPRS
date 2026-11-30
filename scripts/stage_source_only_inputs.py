#!/usr/bin/env python3
"""Stage source-only distribution inputs, not approval or a rebuild attestation."""
import configparser
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile

TREE="6a051ee261211ceef1bcbc41d6d29939dccec734"
REVISION="6c701e068bd0432fbe77175115d0b40b45e2b316"
BUNDLE="9a8084975e03028af277fb516188b8e402b090b203100825581149dd9a39ebc7"
SUPPLEMENT="d1fa3fa31107cadecf6b6541b93699dfb95b90540fd34d1ce1109daafa303f32"
REPACK="cf28519f7015ee2c2c5c71c1c3644054e3fb9ab4fab1f9e1a4a03cb6a0dbf4de"


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def run(*args):
    return subprocess.check_output(args,stderr=subprocess.STDOUT,timeout=120).decode().strip()


def safe(name):
    p=PurePosixPath(name)
    require(p.parts and not p.is_absolute() and ".." not in p.parts and not any(c in name for c in ("\\","\r","\n")),"unsafe path")
    return p


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    external=inp/"external"
    er=json.loads((external/"source-candidate.json").read_text())
    rr=json.loads((inp/"rust/source-candidate.json").read_text())
    rpm=json.loads((inp/"rpm/source-audit.json").read_text())
    ubuntu=json.loads((inp/"ubuntu/ubuntu-source-receipt.json").read_text())
    supplement=json.loads((inp/"supplement/source-supplement.json").read_text())
    require(all(r["tree"]==TREE and not r.get("errors") for r in (er,rr,rpm,ubuntu,supplement)),"receipt tree/error mismatch")
    require(rr["status"]=="RUST_SOURCE_CANDIDATE_ONLY" and er["status"]=="EXTERNAL_SOURCE_CANDIDATE_ONLY" and rpm["status"]=="LINUX_RPM_AND_GCC_SOURCE_EVIDENCE_PASS" and ubuntu["status"]=="HISTORICAL_UBUNTU_SOURCE_CANDIDATES_ONLY" and supplement["status"]=="SOURCE_SUPPLEMENT_CANDIDATE_ONLY","receipt status mismatch")
    result={"schema":1,"status":"SOURCE_ONLY_INPUTS_CANDIDATE_ONLY","tree":TREE,"revision":REVISION,
            "review_bundle_sha256":BUNDLE,"supplement_zip_sha256":SUPPLEMENT,"staged_wheels_zip_sha256":REPACK,
            "distribution_authorized":False,"sources":{},"gitlinks":[],"errors":[],
            "pending":["applicable license and corresponding-source review",
                       "exact historical static archive identity is not fully established",
                       "rebuild/relink admission on the versioned candidate",
                       "final versioned wheel binding and explicit release approval"]}
    files={}
    def add(dest,path,digest):
        safe(dest)
        require(dest not in files and path.is_file() and sha(path)==digest,"missing/hash mismatch "+dest)
        files[dest]=path
        result["sources"][dest]=digest
    def notice_file(root,folder,row,digest):
        p=root/folder/digest
        dest="notices/"+digest
        if dest not in files:
            add(dest,p,digest)
        else:
            require(sha(p)==digest,"duplicate notice hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        name=rr["archive"]["name"]
        add("rust/"+name,inp/"rust"/name,rr["archive"]["sha256"])
        for row in er["repos"]:
            name=row["archive"]
            add("external/"+name,external/name,row["sha256"])
        for row in er["downloads"]:
            add("external/"+row["name"],external/row["name"],row["sha256"])
        for row in er["ubuntu_sources"]:
            folder="ubuntu-"+row["spec"].split("=")[0]
            for name,digest in row["files"].items():
                add("ubuntu/"+folder+"/"+name,external/folder/name,digest)
        for name,digest in rpm["gcc"]["files"].items():
            add("ubuntu/gcc-13/"+name,inp/"rpm/gcc-13"/name,digest)
        for row in ubuntu["sources"]:
            for name,digest in row["files"].items():
                if name.endswith(".log"):
                    continue
                add("ubuntu/"+row["package"]+"/"+row["directory"]+"/"+name,inp/"ubuntu"/row["directory"]/name,digest)
        # Preserve exact historical formulas and the deduplicated candidate notice bytes.
        recipe=json.loads((inp/"recipe/consolidation-receipt.json").read_text())
        linux=json.loads((inp/"linux/static-witness.json").read_text())
        mac=json.loads((inp/"mac/macos-static-witness.json").read_text())
        require(all(r["tree"]==TREE and not r.get("errors") for r in (recipe,linux,mac)),"notice receipt mismatch")
        for row in recipe["formulas"]:
            name=row["name"]+".rb"
            add("homebrew/historical/"+name,inp/"recipe/historical-formulas"/name,row["sha256"])
        for label,r,key,folder in [("recipe",recipe,"notices","notices"),("linux",linux,"source_notices","notices"),
                                    ("mac",mac,"notices","bottle-notices"),("supplement",supplement,"notices","notices")]:
            for row in r[key]:
                member=row.get("member",row.get("path",""))
                if Path(member).name!="INSTALL_RECEIPT.json":
                    notice_file(inp/label,folder,row,row["sha256"])
        # All 13 recorded gitlinks, not just guesses about build-required subsets.
        for repo in er["repos"]:
            links=repo["gitlinks_not_in_archive"]
            if not links:
                continue
            with tarfile.open(external/repo["archive"],"r:gz") as tf:
                members=[m for m in tf.getmembers() if m.isfile() and m.name.endswith("/.gitmodules") and len(PurePosixPath(m.name).parts)==2]
                require(len(members)==1,"missing .gitmodules")
                parser=configparser.ConfigParser(interpolation=None)
                parser.read_string(tf.extractfile(members[0]).read().decode())
            urls={parser[s]["path"]:parser[s]["url"] for s in parser.sections()}
            for line in links:
                meta,path=line.split("\t",1)
                mode,kind,commit=meta.split()
                require(mode=="160000" and kind=="commit" and len(commit)==40,"invalid gitlink")
                safe(path)
                url=urls[path]
                require(url.startswith("https://github.com/") and not any(c in url for c in ("\n","\r","?","#")),"unapproved submodule URL")
                label=repo["repository"].replace("/","-")+"/"+path
                row={"parent":repo["repository"],"path":path,"commit":commit,"url":url,
                     "build_required":"UNREVIEWED","status":"MISSING"}
                result["gitlinks"].append(row)
                try:
                    with tempfile.TemporaryDirectory(dir=work) as git:
                        run("git","init","-q",git)
                        run("git","-C",git,"fetch","--depth=1",url,commit)
                        require(run("git","-C",git,"rev-parse","FETCH_HEAD")==commit,"gitlink revision mismatch")
                        tree=run("git","-C",git,"rev-parse","FETCH_HEAD^{tree}")
                        nested=[x for x in run("git","-C",git,"ls-tree","-r","FETCH_HEAD").splitlines() if x.startswith("160000 ")]
                        dest=work/(commit+".tar.gz")
                        if not dest.exists():
                            run("git","-C",git,"archive","--format=tar.gz","--prefix=source/","--output="+str(dest),"FETCH_HEAD")
                        archive="gitlinks/"+label+"/"+commit+".tar.gz"
                        add(archive,dest,sha(dest))
                        row.update({"status":"COLLECTED","tree":tree,"archive":archive,"sha256":sha(dest),"nested_gitlinks":nested})
                        print("GITLINK_COLLECTED",label,commit,"nested",len(nested),flush=True)
                except Exception as exc:
                    row["error"]=str(exc)
                    result["errors"].append({"gitlink":label,"error":str(exc)})
                    print("GITLINK_UNAVAILABLE",label,str(exc),flush=True)
        require(len(result["gitlinks"])==13,"gitlink inventory mismatch")
        # Upstream tracked build scripts are in their exact source archives.
        # This document describes candidate use without claiming rebuild success.
        guide=work/"BUILD-INPUTS.md"
        guide.write_text("# QuPRS v0.18 source-only input candidate\n\n"
            "Not approved for redistribution. The source tree and wheel digests refer to the existing pre-version candidate.\n\n"
            "Rust: use the included native-source Cargo vendor archive and its Cargo.lock; follow its source replacement instructions.\n"
            "Ganak: use the pinned source and seven dependency revisions in the external archives. Original release.yml uses Release, ENABLE_TESTING=OFF, static Linux, and FLINT 3.2.0-rc1; macOS builds zlib 1.3.1 from source. Review upstream CMake FetchContent overrides and use local exact dependency source paths. Do not allow uncontrolled network resolution.\n"
            "Linux system sources: Ubuntu Ganak GMP/MPFR, glibc, zlib and GCC; AlmaLinux wheel GMP/MPFR source RPMs. Both zlib candidates retained, with stronger witness evidence for ubuntu2.2.\n"
            "macOS: historical GMP/MPFR formula and original source archives. GPMC: exact source and native-release workflow in the external archive. System-library and complete relink obligations require separate admission.\n"
            "Gitlinks: all 13 parent-recorded links are enumerated; any missing or nested link remains explicit. The original release used submodules checkout and testing disabled; applicability is not inferred.\n")
        add("BUILD-INPUTS.md",guide,sha(guide))
        for label,r in [("rust",rr),("external",er),("rpm",rpm),("ubuntu",ubuntu),("supplement",supplement),("recipe",recipe),("linux",linux),("mac",mac)]:
            # Receipt-only provenance, no binaries or modified test wheels.
            p=work/(label+"-receipt.json")
            p.write_text(json.dumps(r,sort_keys=True,indent=2)+"\n")
            add("provenance/"+p.name,p,sha(p))
        if result["errors"]:
            result["status"]="SOURCE_ONLY_INPUTS_INCOMPLETE"
        manifest=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
        (out/"source-only-manifest.json").write_bytes(manifest)
        dest=out/"quprs-source-only-candidate.tar.gz"
        with dest.open("wb") as f,gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0,compresslevel=1) as gz,tarfile.open(fileobj=gz,mode="w|") as tf:
            for name,p in sorted(files.items()):
                info=tarfile.TarInfo(name)
                info.size=p.stat().st_size
                info.mode=0o644
                with p.open("rb") as source:
                    tf.addfile(info,source)
            info=tarfile.TarInfo("source-only-manifest.json")
            info.size=len(manifest)
            tf.addfile(info,io.BytesIO(manifest))
        with tarfile.open(dest,"r:gz") as tf:
            for name,digest in result["sources"].items():
                require(hashlib.file_digest(tf.extractfile(name),"sha256").hexdigest()==digest,"archive replay mismatch")
            require(tf.extractfile("source-only-manifest.json").read()==manifest,"manifest replay mismatch")
        (out/"SHA256SUMS").write_text(f"{sha(dest)}  {dest.name}\n")
        print(result["status"],"files",len(files),"gitlinks",len(result["gitlinks"]),"errors",len(result["errors"]),"sha256",sha(dest),flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
