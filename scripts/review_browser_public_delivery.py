#!/usr/bin/env python3
"""Check mutable public dev site against immutable admitted browser artifact.
No deploy, no rebuild, no credentials; not a stable source delivery approval.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import urllib.parse
import urllib.request
import urllib.error
import time
import zipfile
from review_unified_distribution import PINS, REV, browser, digest_map
from review_existing_source_delivery import TREE, file_sha, require

BASE="https://physicsqoo.github.io/QuPRS/playground/dev/"
INVENTORY="50dddc992cb39fe3837d18dbeeba2465d75f0e8981c69a54348ea2be2f309f49"

def remote(name,expected):
    url=BASE+urllib.parse.quote(name,safe="/")+"?verify="+REV
    req=urllib.request.Request(url,headers={"User-Agent":"QuPRS public source readback"})
    with urllib.request.urlopen(req,timeout=30) as f:
        require(f.status==200 and f.geturl().startswith("https://"),"unexpected HTTP response "+name)
        h=hashlib.sha256()
        count=0
        while chunk:=f.read(1024*1024):
            count+=len(chunk)
            require(count<=64*1024**2,"oversize "+name)
            h.update(chunk)
    require(h.hexdigest()==expected,"public SHA256 mismatch "+name)
    return {"path":name,"sha256":expected,"bytes":count}

def remote_retry(name,expected):
    for attempt in range(3):
        try:
            return remote(name,expected)
        except urllib.error.HTTPError as e:
            if e.code not in (429,502,503,504) or attempt==2:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")

def main():
    inp,out=map(Path,sys.argv[1:3])
    require(file_sha(inp/"inventory.zip")==INVENTORY,"inventory ZIP")
    require(file_sha(inp/"browser.zip")==PINS["browser"][1],"browser ZIP")
    with zipfile.ZipFile(inp/"inventory.zip") as z:
        m=json.loads(z.read("third-party-manifest.json"))
    require(m["engineering_tree"]==TREE and m["status"]=="UNIFIED_DISTRIBUTION_INVENTORY_ONLY" and m["publication_authorized"] is False,"inventory identity")
    with zipfile.ZipFile(inp/"browser.zip") as z:
        require(browser(z)==m["distributions"]["browser"],"browser inventory changed")
        hashes=digest_map(z)
    root,=[n.removesuffix("source-sha.txt") for n in hashes if PurePosixPath(n).name=="source-sha.txt"]
    files={n.removeprefix(root):d for n,d in hashes.items()}
    # Entire exact website, including official source ZIP, nested license texts,
    # JS/WASM binaries and all provenance files; no dependence on browser cache.
    rows=[]; errors=[]
    previous=inp/"prior-delivery.zip"
    if previous.exists():
        require(file_sha(previous)=="a88c6344189f8cee4688ea5b65bc49bb902f0f041e659be2c58e93a2b6f16f88","prior delivery ZIP")
        with zipfile.ZipFile(previous) as z:
            prior=json.loads(z.read("browser-public-delivery.json"))
        require(prior["status"]=="PUBLIC_DEV_BROWSER_BYTES_HOLD" and prior["source_revision"]==REV and prior["engineering_tree"]==TREE and prior["expected_files"]==len(files),"prior identity")
        rows=prior["verified_files"]
        seen={x["path"]:x["sha256"] for x in rows}
        require(len(seen)==len(rows)==199 and all(files.get(n)==h for n,h in seen.items()),"prior readback evidence")
        require(set(files)-set(seen)=={"engines/MEMORY_LIMITS.json"} and len(prior["errors"])==1 and prior["errors"][0]["path"]=="engines/MEMORY_LIMITS.json" and "503" in prior["errors"][0]["error"],"unexpected prior gap")
    remaining={n:d for n,d in files.items() if n not in {x["path"] for x in rows}}
    print("PUBLIC_READBACK_REUSE",len(rows),"remaining",len(remaining),flush=True)
    try:
        remote_retry("source-sha.txt",files["source-sha.txt"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures={pool.submit(remote_retry,n,d):n for n,d in remaining.items()}
            for f in concurrent.futures.as_completed(futures):
                try:rows.append(f.result())
                except Exception as e:errors.append({"path":futures[f],"error":str(e)})
        remote_retry("source-sha.txt",files["source-sha.txt"])
    except Exception as e:
        errors.append({"path":"source-sha.txt","error":str(e)})
    result={"status":"PUBLIC_DEV_BROWSER_BYTES_PASS" if not errors and len(rows)==len(files) else "PUBLIC_DEV_BROWSER_BYTES_HOLD",
        "source_revision":REV,"engineering_tree":TREE,"public_url":BASE,"expected_files":len(files),
        "verified_files":sorted(rows,key=lambda x:x["path"]),"errors":errors,
        "previous_receipt_sha256":file_sha(previous) if previous.exists() else None,"reused_files":len(files)-len(remaining),
        "stable_versioned_delivery_verified":False,"native_public_source_verified":False,
        "distribution_authorized":False,"publication_authorized":False,"third_party_rebuilds":0}
    out.mkdir(parents=True,exist_ok=True)
    (out/"browser-public-delivery.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result["status"],len(rows),"/",len(files),flush=True)
    for e in errors:print("PUBLIC_READBACK_ERROR",e,flush=True)
    require(result["status"]=="PUBLIC_DEV_BROWSER_BYTES_PASS","public dev delivery not admitted")

if __name__=="__main__":
    main()
