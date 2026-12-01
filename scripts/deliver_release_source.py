#!/usr/bin/env python3
"""Source-only release: exact admitted bytes, no rebuild or stable tag mutation.

Plan is read-only. Publication additionally requires the named owner approval.
Never replace an existing release asset. Publish a draft only after all bytes
have been read back; verify anonymously after publication.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
import zipfile

REPO="PhysicsQoo/QuPRS"
# All version-specific pins are derived from the immutable review document.
TAG=TARGET=TREE=REVIEW=DELIVERY_RECEIPT=BASE=VERSION=None
PINS={}
PRODUCERS={}
REVIEW_DOC={}

def configure(path):
    global TAG,TARGET,TREE,REVIEW,DELIVERY_RECEIPT,BASE,VERSION,PINS,PRODUCERS,REVIEW_DOC
    require(path.is_file() and not path.is_symlink(),"review request file")
    raw=path.read_bytes();r=json.loads(raw);REVIEW=sha(raw);REVIEW_DOC=r
    require(r["schema"]==1 and r["status"]=="SOURCE_DELIVERY_REVIEW_CANDIDATE_ONLY"
            and r["source_publication_authorized"] is False and r["distribution_authorized"] is False
            and r["publication_authorized"] is False,"review is not approval")
    VERSION=r["version"];require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",VERSION),"stable version")
    TAG=r["tag"];require(TAG=="source-v"+VERSION,"source-only tag")
    TARGET=r["target"];TREE=r["engineering_tree"];DELIVERY_RECEIPT=r["delivery_receipt_sha256"]
    require(all(re.fullmatch(r"[0-9a-f]{40}",r[k]) for k in ("target","engineering_tree","publisher_revision")),"Git identity")
    require(all(re.fullmatch(r"[0-9a-f]{64}",r[k]) for k in ("request_sha256","delivery_receipt_sha256","external_relink_delta_sha256","browser_sha256")),"review digest")
    require(set(r["inputs"])=={"source","guide"},"source input inventory")
    for k,v in r["inputs"].items():
        expected="quprs-v"+VERSION+("-source-only-candidate.tar.gz" if k=="source" else "-source-delivery.zip")
        require(v["name"]==expected and all(type(v[x]) is int and v[x]>0 for x in ("artifact_id","run_id"))
                and all(re.fullmatch(r"[0-9a-f]{64}",v[x]) for x in ("zip_sha256","sha256"))
                and re.fullmatch(r"[0-9a-f]{40}",v["producer_head"])
                and re.fullmatch(r"\.github/workflows/[A-Za-z0-9_-]+\.yml",v["workflow_path"]),"input identity "+k)
        PINS[k]=(v["artifact_id"],v["run_id"],v["zip_sha256"],v["name"],v["sha256"])
        PRODUCERS[k]=v
    BASE=f"https://github.com/{REPO}/releases/download/{TAG}/"

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def gh(*args):
    return subprocess.check_output(["gh",*args],timeout=180)
def api(path):return json.loads(gh("api",f"/repos/{REPO}/{path}"))
def optional_api(path):
    p=subprocess.run(["gh","api","--include",f"/repos/{REPO}/{path}"],capture_output=True,timeout=60)
    header,sep,body=p.stdout.partition(b"\r\n\r\n")
    if not sep:header,sep,body=p.stdout.partition(b"\n\n")
    status=header.splitlines()[0].split()[1] if sep else b""
    if status==b"404":return None
    require(p.returncode==0 and status==b"200","release lookup failed: "+path)
    return json.loads(body)
def find_release():
    # Draft releases are not necessarily returned by the tag endpoint.
    r=optional_api("releases/tags/"+TAG)
    if r is not None:return r
    pages=json.loads(gh("api","--paginate","--slurp",f"/repos/{REPO}/releases?per_page=100"))
    found=[x for page in pages for x in page if x["tag_name"]==TAG]
    require(len(found)<=1,"duplicate source release")
    return found[0] if found else None

def read_public_retry(p):
    for attempt in range(5):
        try:return read_public(p)
        except (urllib.error.HTTPError,urllib.error.URLError) as exc:
            if attempt==4 or isinstance(exc,urllib.error.HTTPError) and exc.code not in (404,429,502,503,504):raise
            time.sleep(2**attempt)

def download_artifact(pin,root,key):
    ident,run_id,zipsha,name,expected=pin
    meta=api(f"actions/artifacts/{ident}")
    require(meta["id"]==ident and not meta["expired"] and meta["digest"]=="sha256:"+zipsha and meta["workflow_run"]["id"]==run_id,"artifact metadata "+key)
    run=api(f"actions/runs/{run_id}")
    require(run["conclusion"]=="success" and run["status"]=="completed" and run["repository"]["full_name"]==run["head_repository"]["full_name"]==REPO
            and run["head_sha"]==meta["workflow_run"]["head_sha"]==PRODUCERS[key]["producer_head"]
            and run["path"]==PRODUCERS[key]["workflow_path"],"producer "+key)
    zp=root/(key+".zip")
    with zp.open("wb") as f:
        subprocess.run(["gh","api",f"/repos/{REPO}/actions/artifacts/{ident}/zip"],stdout=f,check=True,timeout=180)
    require(digest(zp)==zipsha,"outer artifact "+key)
    with zipfile.ZipFile(zp) as z:
        require(z.namelist().count(name)==1,"unique source asset "+key)
        if key=="guide":
            b=z.read("final-delivery-candidate.json")
            require(sha(b)==DELIVERY_RECEIPT,"final delivery receipt")
            d=json.loads(b)
            require(d["engineering_tree"]==TREE and d["version"]==VERSION and d["request_sha256"]==REVIEW_DOC["request_sha256"]
                    and d["delivery"]["source_sha256"]==PINS["source"][4] and d["delivery"]["guide_sha256"]==expected
                    and d["delivery"]["external_relink_delta_sha256"]==REVIEW_DOC["external_relink_delta_sha256"]
                    and d["browser"]["sha256"]==REVIEW_DOC["browser_sha256"]
                    and d["distribution_authorized"] is False and d["publication_authorized"] is False
                    and d["status"]=="FINAL_DELIVERY_CANDIDATE_ONLY","delivery binding")
        with z.open(name) as src,(root/name).open("wb") as dst:
            import shutil
            shutil.copyfileobj(src,dst)
    p=root/name
    require(digest(p)==expected and 0<p.stat().st_size<2*1024**3,"source asset bytes "+key)
    return p

def owner_approval(path):
    require(path is not None and path.is_file() and not path.is_symlink(),"explicit source-only owner approval absent")
    a=json.loads(path.read_bytes())
    require(a.get("source_publication_authorized") is True and a.get("license_review")=="PASS" and a.get("corresponding_source_review")=="PASS" and a.get("relink_review")=="PASS","source-only review not approved")
    require(a.get("tag")==TAG and a.get("engineering_tree")==TREE and a.get("review_request_sha256")==REVIEW and a.get("delivery_receipt_sha256")==DELIVERY_RECEIPT,"approval identity")
    require(a.get("assets")=={p[3]:p[4] for p in PINS.values()} and a.get("publisher_revision")==REVIEW_DOC["publisher_revision"] and a.get("delivery_artifact_id")==PINS["guide"][0],"approval asset pins")
    require(isinstance(a.get("review_reference"),str) and a["review_reference"].strip(),"owner review reference absent")
    return a

def check_release(release,paths,complete):
    require(release["tag_name"]==TAG and release["target_commitish"]==TARGET,"source release target mismatch")
    require(release["prerelease"] is True,"source release must not be stable")
    expected={p.name:p for p in paths}
    assets=release["assets"]
    require(len(assets)==len({a["name"] for a in assets}),"duplicate release assets")
    names={a["name"] for a in assets}
    require(names<=set(expected) and (not complete or names==set(expected)),"release asset inventory mismatch")
    for a in assets:
        p=expected[a["name"]]
        require(a["state"]=="uploaded" and a["size"]==p.stat().st_size and a["digest"]=="sha256:"+digest(p),"existing asset mismatch "+p.name)
    return names

def read_public(p):
    url=BASE+p.name
    req=urllib.request.Request(url,headers={"User-Agent":"QuPRS source delivery verification","Cache-Control":"no-cache"})
    with urllib.request.urlopen(req,timeout=90) as r:
        require(r.status==200 and r.geturl().startswith("https://"),"public HTTPS source asset")
        h=hashlib.sha256();n=0
        while chunk:=r.read(1024*1024):
            n+=len(chunk);require(n<=p.stat().st_size,"public source size")
            h.update(chunk)
    require(n==p.stat().st_size and h.hexdigest()==digest(p),"anonymous source SHA256 "+p.name)
    return {"url":url,"sha256":h.hexdigest(),"bytes":n}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("out",type=Path);ap.add_argument("--review",type=Path,required=True);ap.add_argument("--publish",action="store_true");ap.add_argument("--approval",type=Path);ap.add_argument("--existing-release-id",type=int)
    args=ap.parse_args()
    configure(args.review)
    if args.publish:owner_approval(args.approval)
    require(os.environ.get("GITHUB_REPOSITORY")==REPO,"trusted repository required")
    require(api(f"git/commits/{TARGET}")["tree"]["sha"]==TREE,"engineering source target")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        paths=[download_artifact(pin,root,key) for key,pin in PINS.items()]
        release=api("releases/"+str(args.existing_release_id)) if args.existing_release_id is not None else find_release()
        if args.existing_release_id is not None:
            require(release["id"]==args.existing_release_id,"recovery release identity")
        tag=optional_api("git/ref/tags/"+TAG)
        if tag is not None:
            require(tag["object"]["type"]=="commit" and tag["object"]["sha"]==TARGET,"existing source tag mismatch")
        if release is not None:
            check_release(release,paths,complete=not release["draft"])
        if args.publish:
            if release is None:
                require(tag is None,"unowned existing source tag")
                release=json.loads(gh("api","--method","POST",f"/repos/{REPO}/releases",
                    "-f","tag_name="+TAG,"-f","target_commitish="+TARGET,
                    "-F","draft=true","-F","prerelease=true","-F","make_latest=false",
                    "-f","name=QuPRS v"+VERSION+" corresponding source",
                    "-f","body=Source-only delivery of fixed source archive and rebuild/relink guide; not a binary release or stable version tag."))
                check_release(release,paths,False)
            if release["draft"]:
                names=check_release(release,paths,False)
                release_id=release["id"]
                upload=f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets"
                require(release["upload_url"]==upload+"{?name,label}","release upload endpoint identity")
                for p in paths:
                    if p.name not in names:
                        from urllib.parse import quote
                        uploaded=json.loads(gh("api","--method","POST",upload+"?name="+quote(p.name,safe=""),
                            "-H","Content-Type: application/octet-stream","--input",str(p)))
                        require(uploaded["name"]==p.name and uploaded["digest"]=="sha256:"+digest(p)
                            and uploaded["size"]==p.stat().st_size,"uploaded asset identity")
                release=api("releases/"+str(release_id));check_release(release,paths,True)
                verified=root/"draft-readback";verified.mkdir()
                for p in paths:
                    asset,=[a for a in release["assets"] if a["name"]==p.name]
                    with (verified/p.name).open("wb") as f:
                        subprocess.run(["gh","api","-H","Accept: application/octet-stream",
                            f"/repos/{REPO}/releases/assets/{asset['id']}"],stdout=f,check=True,timeout=180)
                    require(digest(verified/p.name)==digest(p),"draft asset readback "+p.name)
                release=json.loads(gh("api","--method","PATCH",f"/repos/{REPO}/releases/{release_id}",
                    "-F","draft=false","-F","prerelease=true","-f","make_latest=false"))
                check_release(release,paths,True)
                require(not release["draft"],"source release remains draft")
            release=api("releases/tags/"+TAG);check_release(release,paths,True)
            require(not release["draft"],"source release still draft")
            tag=api("git/ref/tags/"+TAG)
            require(tag["object"]["type"]=="commit" and tag["object"]["sha"]==TARGET,"published source tag identity")
            public=[read_public_retry(p) for p in paths]
            status="SOURCE_PUBLIC_DELIVERY_PASS"
        else:
            public=[]
            status="SOURCE_DELIVERY_PLAN_PASS"
        receipt={"status":status,"tag":TAG,"target":TARGET,"tree":TREE,"review_request_sha256":REVIEW,
                 "assets":[{"name":p.name,"sha256":digest(p),"bytes":p.stat().st_size,"proposed_url":BASE+p.name} for p in paths],
                 "existing_release":None if release is None else {"id":release["id"],"draft":release["draft"]},
                 "public_readback":public,"publication_performed_or_reconciled":args.publish,"stable_tag_mutated":False}
        args.out.mkdir(parents=True,exist_ok=True)
        (args.out/"source-delivery-receipt.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
        print(status,json.dumps(receipt,sort_keys=True),flush=True)

if __name__=="__main__":main()
