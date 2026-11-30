#!/usr/bin/env python3
"""Stage exact WASM-core dependency notices from pinned Cargo inputs; no build."""
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
import urllib.request
import concurrent.futures
from review_existing_source_delivery import TREE, file_sha, require, sha
from review_unified_distribution import REV, CRATE, read, candidate_notice

PINS={
 "core":"58ff85cdf5f90ae45cfe97a6157dedfd4025a627f37d87fe9a174a941a67377d",
 "rust-source":"301395980f28806a2c20d4d39c2599478e9fd3e70a29ef63cdda51c028b1e23a",
 "crate":"ef2b671192fd45aeec123d6a5ea42f06a3bc860c672d0d3265577a25b6d24607",
 "inventory":"50dddc992cb39fe3837d18dbeeba2465d75f0e8981c69a54348ea2be2f309f49",
}
RUST_SOURCE="545f1ab51e0d8a41466fd71958ca57f3cdd4cee989e3a54024e95ad7d8b0bf71"
TARGET="wasm32-unknown-unknown"
ATTR=re.compile(r"copyright|SPDX-License-Identifier|adapted from|derived from|copied from",re.I)

def cmd(*args,cwd):
    return subprocess.check_output(args,cwd=cwd,text=True,timeout=120).strip()

def graph(project,vendor,edges):
    lock=project/"rust/Cargo.lock"
    before=file_sha(lock)
    raw=cmd("cargo","tree","--locked","--offline","--manifest-path",str(project/"rust/Cargo.toml"),
      "--target",TARGET,"-p","quprs-web","--edges",edges,"--prefix","none","--format","{p}",
      "--config",'source.crates-io.replace-with="vendored-sources"',
      "--config",'source.vendored-sources.directory='+json.dumps(str(vendor)),cwd=project)
    require(file_sha(lock)==before,"lock mutation")
    pairs=set()
    for line in raw.splitlines():
        m=re.match(r"^([A-Za-z0-9_-]+) v([^ ]+)(?: |$)",line)
        require(m is not None,"unrecognized tree line "+line)
        pairs.add(m.groups())
    return pairs,raw

def crate_scope(inp,project):
    with zipfile.ZipFile(inp/"crate.zip") as z:
        data=read(z,"quprs-0.18.0.crate")
    require(sha(data)==CRATE,"crate digest")
    root="quprs-0.18.0/"
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
        members=[n for n in t.getmembers() if n.isfile()]
        paths={n.name.removeprefix(root):n for n in members}
        require(len(paths)==len(members) and all(n.name.startswith(root) for n in members),"crate path inventory")
        manifest=tomllib.loads(t.extractfile(paths["Cargo.toml"]).read().decode())
        require(manifest["package"]["license"]=="MIT","crate license")
        matches={};attribution=[];unknown=[]
        for p,n in sorted(paths.items()):
            b=t.extractfile(n).read()
            require(not p.startswith(("vendor/","wmc_tools/")) and not p.endswith((".wasm",".so",".dll",".dylib",".exe",".a",".o")) and not b.startswith((b"\x7fELF",b"MZ",b"\x00asm")),"unexpected binary "+p)
            if p.endswith((".rs",".c",".h",".cpp",".hpp",".md")):
                f=project/("LICENSE.md" if p=="LICENSE.md" else "rust/quprs/"+p)
                if f.is_file():
                    require(sha(b)==file_sha(f),"crate source mismatch "+p)
                    matches[p]=sha(b)
                else:unknown.append(p)
                attribution.extend({"path":p,"line":i,"text":l[:400]} for i,l in enumerate(b.decode("utf-8",errors="replace").splitlines(),1) if ATTR.search(l))
        return {"sha256":CRATE,"file_count":len(paths),"source_matches":matches,"unmapped_sources":unknown,
          "attribution_candidates":attribution,"notice_candidates":[p for p in paths if candidate_notice(p)],
          "bundled_binary_candidates":[],"license_expression":"MIT","review":"actual source-only package; attribution review separate"}

def main():
    project,inp,out=(Path(x).resolve() for x in sys.argv[1:4]);out.mkdir(parents=True,exist_ok=True)
    require(cmd("git","rev-parse","HEAD",cwd=project)==REV and cmd("git","rev-parse","HEAD^{tree}",cwd=project)==TREE,"engineering identity")
    rustc=cmd("rustc","--version",cwd=project);require("rustc 1.100.1" in rustc,"toolchain")
    for n,d in PINS.items():require(file_sha(inp/(n+".zip"))==d,"ZIP digest "+n)
    with zipfile.ZipFile(inp/"inventory.zip") as z:
        inventory=json.loads(read(z,"third-party-manifest.json"))
    require(inventory["engineering_tree"]==TREE,"inventory identity")
    with zipfile.ZipFile(inp/"core.zip") as z:
        lock=read(z,"build-evidence/Cargo.lock")
        require(lock==(project/"rust/Cargo.lock").read_bytes(),"actual browser lock")
        wasm=read(z,"web/pkg/quprs_web_bg.wasm")
        require(sha(wasm)==inventory["distributions"]["browser"]["build_provenance"]["core_wasm_sha256"],"core wasm digest")
    packages={(p["name"],p["version"]):p for p in tomllib.loads(lock.decode())["package"]}
    crate=crate_scope(inp,project)
    print("CRATE_SOURCE_SCOPE",len(crate["source_matches"]),"unmapped",crate["unmapped_sources"],"attributions",crate["attribution_candidates"],flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        temp=Path(tmp);archive=temp/"rust-source.tar.gz"
        with zipfile.ZipFile(inp/"rust-source.zip") as z:
            r=json.loads(read(z,"source-candidate.json"))
            require(r["tree"]==TREE and r["archive"]["sha256"]==RUST_SOURCE,"source receipt")
            print("SOURCE_LOCK_IDENTITY","native",r["lock_sha256"],"browser",sha(lock),flush=True)
            with z.open(r["archive"]["name"]) as src,archive.open("wb") as dst:shutil.copyfileobj(src,dst)
        require(file_sha(archive)==RUST_SOURCE,"source archive")
        with tarfile.open(archive,"r:gz") as t:
            members=[n for n in t.getmembers() if n.name.startswith("native-source/vendor/")]
            require(len({n.name for n in members})==len(members) and all((n.isfile() or n.isdir()) and ".." not in PurePosixPath(n.name).parts for n in members),"vendor inventory")
            t.extractall(temp,members=members,filter="data")
        vendor=temp/"native-source/vendor"
        # The Python sdist lock can be a narrower workspace than the exact
        # Browser build lock. Retain matching vendored packages; fetch only
        # absent official .crate sources and verify the Browser lock digest.
        supplements={}
        absent=[]
        for (name,version),p in sorted(packages.items()):
            if not p.get("source","").startswith("registry+"):
                require(not p.get("source"),"unsupported source kind "+name)
                continue
            require(re.fullmatch(r"[A-Za-z0-9_-]+",name) and re.fullmatch(r"[0-9A-Za-z.+-]+",version),"unsafe registry identity")
            folder=vendor/(name+"-"+version)
            if folder.is_dir():
                cs=json.loads((folder/".cargo-checksum.json").read_text())
                require(cs["package"]==p["checksum"],"existing package lock mismatch "+name)
            else:absent.append((name,version,p["checksum"]))
        def supplement(row):
            name,version,digest=row
            filename=name+"-"+version+".crate"
            url="https://static.crates.io/crates/"+name+"/"+filename
            with urllib.request.urlopen(url,timeout=60) as response:
                data=response.read(128*1024**2+1)
            require(len(data)<=128*1024**2 and sha(data)==digest,"official crate digest "+name)
            folder=vendor/(name+"-"+version)
            with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
                ms=t.getmembers()
                require(len({n.name for n in ms})==len(ms) and all((n.isfile() or n.isdir()) and not PurePosixPath(n.name).is_absolute() and ".." not in PurePosixPath(n.name).parts and PurePosixPath(n.name).parts[0]==folder.name for n in ms),"unsafe .crate source")
                t.extractall(vendor,filter="data")
            require(not (folder/".cargo-checksum.json").exists(),"unexpected registry checksum member")
            files={f.relative_to(folder).as_posix():file_sha(f) for f in folder.rglob("*") if f.is_file()}
            (folder/".cargo-checksum.json").write_text(json.dumps({"package":digest,"files":files},sort_keys=True))
            return filename,data
        print("BROWSER_LOCK_SOURCE_SUPPLEMENTS",len(absent),flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for filename,data in pool.map(supplement,absent):
                supplements[filename]=data
        normal,nt=graph(project,vendor,"normal")
        with_build,bt=graph(project,vendor,"normal,build")
        require(normal<=with_build and normal<=set(packages),"target resolution")
        require(not any(n in {"rawmocs","rug","gmp-mpfr-sys"} for n,v in normal),"unexpected native numerical dependency")
        rows=[];missing=[];payload={}
        for name,version in sorted(normal):
            p=packages[(name,version)]
            if name in {"quprs","quprs-web"}:
                require(not p.get("source"),"unexpected first-party source")
                continue
            require(p["source"].startswith("registry+"),"unresolved registry "+name)
            folder=vendor/(name+"-"+version)
            meta=tomllib.loads((folder/"Cargo.toml").read_text())["package"]
            cs=json.loads((folder/".cargo-checksum.json").read_text())
            require(cs["package"]==p["checksum"],"registry digest "+name)
            actual={f.relative_to(folder).as_posix():file_sha(f) for f in folder.rglob("*") if f.is_file() and f.name!=".cargo-checksum.json"}
            require(actual==cs["files"],"vendor file checksum "+name)
            notices={n:h for n,h in actual.items() if candidate_notice(n) or PurePosixPath(n).name.upper().startswith("AUTHORS")}
            if meta.get("license-file"):
                n=meta["license-file"];require(n in actual,"license-file absent "+name);notices[n]=actual[n]
            if not notices:missing.append(folder.name)
            for n in notices:payload["licenses/quprs-core/registry/"+folder.name+"/"+n]=(folder/n).read_bytes()
            rows.append({"component":name,"version":version,"registry_checksum":p["checksum"],"license_expression":meta.get("license"),
              "license_file":meta.get("license-file"),"source_member":"native-source/vendor/"+folder.name,"notice_candidates":notices})
        sysroot=Path(cmd("rustc","--print","sysroot",cwd=project));toolchain={}
        for f in sorted((sysroot/"share/doc/rust").glob("*")):
            if f.is_file() and candidate_notice(f.name):
                n="licenses/quprs-core/toolchain/"+f.name;payload[n]=f.read_bytes();toolchain[n]=sha(payload[n])
        result={"schema":1,"status":"WASM_CORE_NOTICE_PAYLOAD_CANDIDATE_ONLY","engineering_tree":TREE,"source_revision":REV,
          "core_wasm_sha256":sha(wasm),"cargo_lock_sha256":sha(lock),"source_archive_sha256":RUST_SOURCE,"native_lock_sha256":r["lock_sha256"],"supplemented_registry_sources":{n:sha(b) for n,b in sorted(supplements.items())},"target":TARGET,"rustc":rustc,
          "normal_registry_components":rows,"build_only_resolution_candidates":[{"name":n,"version":v} for n,v in sorted(with_build-normal)],
          "missing_notice_candidates":missing,"toolchain_notice_candidates":toolchain,"crate":crate,
          "scope":"Cargo target normal resolution includes possible host proc macros; not proof of final linker reachability",
          "remaining":["review missing notices and applicable license alternatives","Rust runtime and wasm-bindgen generated code notices","recipient-facing site packaging and review"],
          "distribution_authorized":False,"publication_authorized":False,"third_party_rebuilds":0,"payload":{n:sha(b) for n,b in sorted(payload.items())}}
        data=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
        (out/"core-target-notice-review.json").write_bytes(data)
        (out/"cargo-tree-normal.txt").write_text(nt+"\n");(out/"cargo-tree-build.txt").write_text(bt+"\n")
        with zipfile.ZipFile(out/"quprs-core-notice-payload.zip","w") as z:
            for n,b in sorted({**payload,"core-target-notice-review.json":data}.items()):
                i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED;i.external_attr=0o100644<<16;z.writestr(i,b)
        if supplements:
            with zipfile.ZipFile(out/"browser-lock-source-supplement.zip","w") as z:
                for n,b in sorted(supplements.items()):
                    i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.compress_type=zipfile.ZIP_STORED;i.external_attr=0o100644<<16;z.writestr(i,b)
            print("BROWSER_SOURCE_SUPPLEMENT_SHA256",file_sha(out/"browser-lock-source-supplement.zip"),flush=True)
        print(result["status"],"registry",len(rows),"build_only",len(with_build-normal),"notices",len(payload),"missing",missing,"toolchain",list(toolchain),flush=True)
        print("CORE_NOTICE_PAYLOAD_SHA256",file_sha(out/"quprs-core-notice-payload.zip"),flush=True)

if __name__=="__main__":main()
