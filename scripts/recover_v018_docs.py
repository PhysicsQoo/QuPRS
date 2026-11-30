#!/usr/bin/env python3
"""Recover only the reviewed v0.18.0 docs; never rebuild or overwrite other subtrees."""
import hashlib, json, os, shutil, subprocess, sys, tarfile, time, urllib.request, zipfile
from pathlib import Path, PurePosixPath
REPO="PhysicsQoo/QuPRS"
TAG="v0.18.0"
SOURCE="2e9a8280a1f05a2716d8b1d8416d69d6aa1529d3"
TAGOBJ="a00d7d80793795582b5763b5736edfd644ab0797"
BASE="3ec82550d3db909ba8e3fb5a9b7680a6f91eca6e"
DOCS="ddd4f9efc65efeff9d88aa726ade0167925e8443"
ART=15371514836
ZIP="e61b740804fff456fcb2985e76b2ccf1b3c8efacef04b5064d19226d5760c994"
RUN=46405940802
PUBLIC="https://physicsqoo.github.io/QuPRS/docs/"
def check(ok,msg):
    if not ok:raise ValueError(msg)
def run(*args,cwd=None):
    return subprocess.check_output(args,cwd=cwd,text=True,timeout=180).strip()
def api(path):return json.loads(run("gh","api",f"/repos/{REPO}/{path}"))
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def versions(data):
    v=json.loads(data)
    return [x["version"] for x in v if "stable" in x.get("aliases",[])]
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"Cache-Control":"no-cache"}),timeout=30) as r:
        check(r.status==200 and r.geturl().startswith("https://"),"public HTTP")
        return r.read()
def main():
    pages,root,out=map(lambda x:Path(x).resolve(),sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    check(os.environ.get("GITHUB_REPOSITORY")==REPO,"repository")
    t=api("git/ref/tags/"+TAG)
    check(t["object"]=={"sha":TAGOBJ,"type":"tag","url":f"https://api.github.com/repos/{REPO}/git/tags/{TAGOBJ}"},"tag identity")
    t=api("git/tags/"+TAGOBJ)
    check(t["verification"]["verified"] and t["object"]["sha"]==SOURCE,"signature")
    r=api("releases/tags/"+TAG)
    check(r["id"]==463251236 and not r["draft"] and not r["prerelease"],"release")
    jobs=api(f"actions/runs/{RUN}/jobs?per_page=100")["jobs"]
    check(any(j["id"]==141804297462 and j["conclusion"]=="success" for j in jobs),"reviewed docs producer")
    check(any(j["id"]==141804573280 and j["conclusion"]=="success" for j in jobs),"browser publication")
    meta=api(f"actions/artifacts/{ART}")
    check(not meta["expired"] and meta["workflow_run"]["id"]==RUN and meta["digest"]=="sha256:"+ZIP,"artifact identity")
    zp=root/"review.zip"
    with zp.open("wb") as f:subprocess.run(["gh","api",f"/repos/{REPO}/actions/artifacts/{ART}/zip"],stdout=f,check=True,timeout=180)
    check(sha(zp)==ZIP,"artifact digest")
    with zipfile.ZipFile(zp) as z:
        check(set(z.namelist())=={"tag.txt","source-sha.txt","base-sha.txt","docs.tar.gz"},"artifact inventory")
        for n,v in {"tag.txt":TAG,"source-sha.txt":SOURCE,"base-sha.txt":BASE}.items():check(z.read(n).decode().strip()==v,n)
        with z.open("docs.tar.gz") as src,(root/"docs.tar.gz").open("wb") as dst:shutil.copyfileobj(src,dst)
    unpack=root/"unpacked";unpack.mkdir()
    with tarfile.open(root/"docs.tar.gz","r:gz") as t:
        ms=t.getmembers();check(len({m.name for m in ms})==len(ms),"duplicate members")
        for m in ms:
            p=PurePosixPath(m.name)
            check(p.parts and p.parts[0]=="docs" and not p.is_absolute() and ".." not in p.parts and (m.isfile() or m.isdir()),"unsafe archive member "+m.name)
        t.extractall(unpack,filter="data")
    docs=unpack/"docs"
    check((docs/TAG/"source-sha.txt").read_text().strip()==SOURCE and (docs/TAG/"rust-api/quprs/index.html").is_file(),"reviewed site source")
    check(versions((docs/"versions.json").read_bytes())==[TAG],"reviewed stable alias")
    check(not run("git","status","--porcelain",cwd=pages),"dirty checkout")
    before=run("git","rev-parse","HEAD",cwd=pages)
    check(api("git/ref/heads/gh-pages")["object"]["sha"]==before,"Pages drift")
    check(run("git","rev-parse","HEAD:docs",cwd=pages)==DOCS,"docs subtree changed; stop")
    check(not (pages/"docs"/TAG).exists(),"immutable docs already exists")
    check(run("git","rev-parse","HEAD:playground",cwd=pages),"playground tree absent")
    shutil.rmtree(pages/"docs");shutil.copytree(docs,pages/"docs")
    run("git","add","--","docs",cwd=pages)
    changes=run("git","diff","--cached","--name-only",cwd=pages).splitlines()
    check(changes and all(p.startswith("docs/") for p in changes),"scope")
    tree=run("git","write-tree",cwd=pages)
    # compare all top-level entries except docs, including immutable browser snapshot.
    def other(ref):return [l for l in run("git","ls-tree",ref,cwd=pages).splitlines() if not l.endswith("\tdocs")]
    check(other(tree)==other(before),"non-docs tree changed")
    run("git","-c","user.name=github-actions[bot]","-c","user.email=41898282+github-actions[bot]@users.noreply.github.com","commit","-qm","docs: recover reviewed v0.18.0 publication after independent Playground update",cwd=pages)
    published=run("git","rev-parse","HEAD",cwd=pages)
    check(other(published)==other(before),"non-docs commit changed")
    check(api("git/ref/heads/gh-pages")["object"]["sha"]==before,"Pages drift before push")
    run("git","push","origin","HEAD:gh-pages",cwd=pages)
    check(api("git/ref/heads/gh-pages")["object"]["sha"]==published,"remote publication drift")
    receipt={"status":"DOCS_RECOVERY_GIT_PASS","published":published,"prior":before,"reviewed_base":BASE,"base_docs_tree":DOCS,"docs_tree":run("git","rev-parse","HEAD:docs",cwd=pages),"playground_tree":run("git","rev-parse","HEAD:playground",cwd=pages),"artifact_id":ART,"artifact_sha256":ZIP,"changed_paths":len(changes),"rebuilds":0}
    (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(receipt["status"],json.dumps(receipt),flush=True)
    # Request a legacy build only if no usable exact-SHA run appears.
    started=time.monotonic();requested=False
    while time.monotonic()-started<900:
        runs=api("actions/runs?branch=gh-pages&per_page=100")["workflow_runs"]
        exact=[r for r in runs if r["name"]=="pages build and deployment" and r["head_sha"]==published]
        if any(r["conclusion"]=="success" for r in exact):break
        active=any(r["status"]!="completed" for r in exact)
        if not active and any(r["conclusion"] not in ("cancelled","skipped",None) for r in exact):raise ValueError("Pages build failed")
        if not active and not requested and time.monotonic()-started>75:
            run("gh","api","--method","POST",f"/repos/{REPO}/pages/builds");requested=True
        time.sleep(10)
    else:raise ValueError("Pages deployment timeout")
    # Actual anonymous public readback: source identity, stable alias and representative pages.
    for attempt in range(12):
        try:
            check(get(PUBLIC+TAG+"/source-sha.txt?v="+published).decode().strip()==SOURCE,"public source")
            check(versions(get(PUBLIC+"versions.json?v="+published))==[TAG],"public stable alias")
            for path in (TAG+"/index.html",TAG+"/rust-api/quprs/index.html","stable/"):
                check(b"<html" in get(PUBLIC+path+"?v="+published).lower(),"public HTML "+path)
            break
        except Exception:
            if attempt==11:raise
            time.sleep(10)
    receipt["status"]="DOCS_RECOVERY_PUBLIC_PASS"
    (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(receipt["status"],json.dumps(receipt),flush=True)
if __name__=="__main__":main()
