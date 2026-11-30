#!/usr/bin/env python3
"""Review release-asset lineage and nested source notices, not publication approval."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

TREE="6a051ee261211ceef1bcbc41d6d29939dccec734"
ASSETS=[
 ("madler/zlib", "v1.3.1", "zlib-1.3.1.tar.gz", 147136750, 1512791, "eb5e982f-74dc-4279-8d04-e2f5d43ae3b5"),
 ("flintlib/flint", "v3.2.0-rc1", "flint-3.2.0-rc1.tar.gz", 221854989, 8374279, "ce6d37fc-b737-411f-8530-5eada7080241"),
]
NOTICE=re.compile(r"^(licen[cs]e|copying|copyright|notice|authors|legal|patents)([._ -].*|$)",re.I)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def run(*args,cwd=None):
    return subprocess.check_output(args,cwd=cwd,stderr=subprocess.STDOUT,timeout=180)


def safe(name):
    p=PurePosixPath(name)
    require(not p.is_absolute() and ".." not in p.parts and not any(c in name for c in ("\\","\n","\r")),"unsafe archive path")
    return p


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    external=inp/"external"
    r=json.loads((external/"source-candidate.json").read_text())
    a=json.loads((inp/"rpm-gcc/source-audit.json").read_text())
    require(r["tree"]==a["tree"]==TREE and not r["errors"] and not a["errors"],"prior receipt mismatch")
    result={"tree":TREE,"status":"SOURCE_SUPPLEMENT_CANDIDATE_ONLY","distribution_authorized":False,
            "release_assets":[],"notices":[],"archive_coverage":[],"errors":[],
            "pending":["historical download digest absent; asset lineage does not prove historical bytes cryptographically",
                       "manual review of applicable licenses and build-required submodules",
                       "complete rebuild/relink contract and versioned wheel binding"]}
    for repo,tag,name,asset,size,guid in ASSETS:
        try:
            row,=[x for x in r["downloads"] if x["name"]==name]
            require(sha(external/name)==row["sha256"],"prior archive hash mismatch")
            meta=json.loads(run("curl","-fsSL","--max-time","45",f"https://api.github.com/repos/{repo}/releases/tags/{tag}"))
            found,=[x for x in meta["assets"] if x["id"]==asset]
            require(found["name"]==name and found["size"]==size,"asset metadata mismatch")
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/name
                effective=run("curl","-fsSL","--retry","1","--max-time","90","-o",str(p),"-w","%{url_effective}",found["browser_download_url"]).decode()
                require(p.stat().st_size==size and sha(p)==row["sha256"],"current download differs from archived source")
                match=bool(re.search(r"/"+re.escape(guid)+r"(?:\?|$)",effective))
                # Do not persist expiring signed redirect credentials.
                result["release_assets"].append({"repo":repo,"tag":tag,"name":name,"asset_id":asset,
                    "sha256":sha(p),"size":size,"created_at":found["created_at"],"updated_at":found["updated_at"],
                    "historical_redirect_guid":guid,"current_redirect_guid_match":match,
                    "github_digest":found.get("digest"),"historical_digest_verified":False})
                print("ASSET_LINEAGE",name,asset,"guid_match",match,"sha256",sha(p),flush=True)
        except Exception as exc:
            result["errors"].append({"component":name,"error":str(exc)})
    def save(label,name,data):
        require(len(data)<=8*1024*1024,"oversize notice")
        h=hashlib.sha256(data).hexdigest()
        p=out/"notices"/h
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(data)
        result["notices"].append({"source":label,"member":name,"sha256":h})
    def scan_tar(p,label,depth=0):
        count=0
        with tarfile.open(p,"r:*") as tf:
            for m in tf:
                safe(m.name)
                if not m.isfile():
                    continue
                if NOTICE.match(PurePosixPath(m.name).name):
                    require(m.size<=8*1024*1024,"oversize notice")
                    save(label,m.name,tf.extractfile(m).read())
                    count+=1
                elif depth<2 and m.name.endswith((".tar.gz",".tar.xz",".tar.bz2",".tgz")):
                    require(m.size<=512*1024*1024,"oversize nested archive")
                    with tempfile.TemporaryDirectory() as tmp:
                        child=Path(tmp)/PurePosixPath(m.name).name
                        with child.open("wb") as f:
                            import shutil
                            shutil.copyfileobj(tf.extractfile(m),f)
                        scan_tar(child,label+"/"+m.name,depth+1)
        result["archive_coverage"].append({"source":label,"direct_notice_count":count})
    for row in r["downloads"]:
        name=row["name"]
        p=external/name
        if not name.endswith(".src.rpm"):
            continue
        try:
            require(sha(p)==row["sha256"],"RPM hash mismatch")
            with tempfile.TemporaryDirectory() as tmp:
                work=Path(tmp)
                # Source RPMs have already been signature-verified by prior scoped audit.
                raw=run("rpm2cpio",str(p))
                import io
                listing=subprocess.run(["cpio","-t"],input=raw,capture_output=True,check=True).stdout.decode().splitlines()
                for member in listing:
                    safe(member)
                subprocess.run(["cpio","-id","--no-absolute-filenames"],input=raw,cwd=work,capture_output=True,check=True)
                for f in sorted(work.rglob("*")):
                    if f.is_symlink() or not f.is_file():
                        continue
                    if NOTICE.match(f.name):
                        save(name,str(f.relative_to(work)),f.read_bytes())
                    if f.name.endswith((".tar.gz",".tar.xz",".tar.bz2",".tgz")):
                        scan_tar(f,name+"/"+f.name)
        except Exception as exc:
            result["errors"].append({"component":name,"error":str(exc)})
    for name,digest in a["gcc"]["files"].items():
        p=inp/"rpm-gcc/gcc-13"/name
        try:
            require(sha(p)==digest,"GCC source hash mismatch")
            if name.endswith((".tar.gz",".tar.xz",".tar.bz2",".tgz")):
                scan_tar(p,"gcc-13/"+name)
        except Exception as exc:
            result["errors"].append({"component":name,"error":str(exc)})
    (out/"source-supplement.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result["status"],"assets",len(result["release_assets"]),"nested notices",len(result["notices"]),"errors",len(result["errors"]),flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
