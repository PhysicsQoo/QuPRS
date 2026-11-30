#!/usr/bin/env python3
"""Read-only replay of production publisher code, never write approved request."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from unittest.mock import patch
import urllib.error

REPO="PhysicsQoo/QuPRS"
PUBLISHER="0c7d8ca6d51ed357ce74ab797485a570d18960a9"
REQUEST={"artifact_id":15357115373,"zip_sha256":"8000d9b74b04ef987bb7db81b57dfd5059425921c4dab2d9480074c7362445d3",
         "run_id":46376501653,"sha256":"e1ff933549422f6bf012f08465e1aa232e844162abd58e611fbcad02009b4fc1"}
CRATE={"artifact_id":15358070495,"zip_sha256":"ef2b671192fd45aeec123d6a5ea42f06a3bc860c672d0d3265577a25b6d24607",
       "run_id":46378477536,"sha256":"00ab97d47f4e14c69141994c796d85fb0547d10fa0221775a189aab679822ee7","rust_toolchain":"1.100.1"}
DELIVERY={"artifact_id":15363914021,"zip_sha256":"b39c69a239c6a71240d0773fcf0adc0535c7b481cd9b71f25e858a9dc6891918",
          "run_id":46394390407,"browser_sha256":"30ff87c0b0ba5cdc959591f046f11c8214e049bce4cece7aa29b38443a57d807",
          "guide_sha256":"753cbad2233ded027b607a5aa31e2a76754e89f889bb934b9f46c92b6a557966",
          "browser_source_revision":"c40c70ac0f0f5614891adc299dd4b7d1e6884e59"}

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def run(*args,cwd=None):return subprocess.check_output(args,cwd=cwd,text=True,timeout=120).strip()
def reject(fn,label):
    try:fn()
    except (ValueError,KeyError,FileNotFoundError,zipfile.BadZipFile):return label
    raise AssertionError("accepted tampered "+label)
def import_path(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def main():
    project,out=(Path(x).resolve() for x in sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
    os.chdir(project);sys.path.insert(0,str(project/"scripts"))
    import prepare_admitted_release as pub
    import release_delivery as delivery
    require(run("git","rev-parse","HEAD")==PUBLISHER,"publisher revision")
    require(not pub.REQUEST_PATH.exists(),"approved request must not exist")
    negative=[reject(lambda:pub.approval(pub.REQUEST_PATH),"missing explicit approval")]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        a={"version":"0.18.0","request":REQUEST,"crate":CRATE,"delivery":dict(DELIVERY),
          "input_runs":{"binding":46370740340,"source":46371684711,"relink":46371684711,"sdist":46365246538},
          "distribution_authorized":False,"publication_authorized":False,"license_review":"PENDING_OWNER_REVIEW",
          "corresponding_source_review":"PENDING_PUBLIC_DELIVERY","relink_review":"REPRESENTATIVE_WITNESSES_PASS_REVIEW_PENDING",
          "review_reference":"PENDING_OWNER_APPROVAL"}
        r=pub.read_request(a,root)
        changes=run("git","diff","--name-only","--no-renames",r["revision"],PUBLISHER).splitlines()
        a["publisher_files"]={p:sha(Path(p).read_bytes()) for p in changes}
        pub.check_source_scope(a,r,PUBLISHER)
        pub.collect_inputs(a,r,root/"staged",root)
        pub.successful_run(DELIVERY["run_id"])
        with pub.archive(DELIVERY,root,"delivery") as z:
            raw=pub.read(z,"final-delivery-candidate.json");d=json.loads(raw)
            a["delivery"]["sha256"]=sha(raw)
            a["source_delivery_url"]=d["delivery"]["source_url"];a["source_guide_url"]=d["delivery"]["guide_url"]
            first,row=next(iter(d["wheels"].items()))
            orig=(root/"staged/python"/first).read_bytes()
            mod=pub.read(z,"wheels/"+row["platform"]+"/"+first)
            negative.append(reject(lambda:delivery.check_wheel(orig,mod+b"x",row,d["delivery"]),"tampered wheel ZIP"))
            site=pub.read(z,d["browser"]["name"])
            negative.append(reject(lambda:delivery.check_site(site+b"x",d),"tampered browser ZIP"))
            negative.append(reject(lambda:delivery.check_receipt({**a,"source_guide_url":"https://invalid.example"},r,raw),"wrong source guide URL"))
            delivery.stage_delivery(a,r,z,root/"staged")
        e=delivery.check_site(site,d)
        browser=root/"browser";browser.mkdir()
        for n,b in e.items():
            p=browser/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        fixture=root/"pages";fixture.mkdir()
        run("git","init","-q",str(fixture))
        run("git","-C",str(fixture),"config","user.name","Fixture")
        run("git","-C",str(fixture),"config","user.email","fixture@example.invalid")
        (fixture/"unrelated.txt").write_text("unchanged\n")
        run("git","-C",str(fixture),"add","unrelated.txt");run("git","-C",str(fixture),"commit","-qm","fixture")
        stage=import_path("stage_versioned",project/"scripts/web/stage-versioned-pages.py")
        stage.stage(browser,fixture,"snapshot","v0.18.0",d["browser"]["source_revision"])
        stage.stage(browser,fixture,"promote","v0.18.0",d["browser"]["source_revision"])
        require(stage.files(fixture/"playground/v0.18.0")==e and (fixture/"unrelated.txt").read_text()=="unchanged\n","stable site staging scope")
        require(json.loads((fixture/"playground/stable-release.json").read_text())["source_sha"]==d["browser"]["source_revision"],"engineering source identity")
        # Unit-check anonymous HTTP logic without claiming that candidate URLs are public.
        readback=import_path("readback",project/"scripts/web/verify_public_browser_assets.py")
        class Response(io.BytesIO):
            status=200
            def geturl(self):return "https://example.invalid/site"
        from urllib.parse import urlsplit,unquote
        calls={}
        def fake(req,timeout):
            n=unquote(urlsplit(req.full_url).path.removeprefix("/site/"))
            calls[n]=calls.get(n,0)+1
            if n=="NOTICE.md" and calls[n]==1:raise urllib.error.HTTPError(req.full_url,503,"transient",{},None)
            return Response(e[n])
        with patch.object(readback.urllib.request,"urlopen",side_effect=fake),patch.object(readback.time,"sleep"):
            readback.verify(browser,"https://example.invalid/site",d["browser"]["source_revision"])
        require(calls["NOTICE.md"]==2,"transient retry")
        def corrupt(req,timeout):
            n=unquote(urlsplit(req.full_url).path.removeprefix("/site/"))
            return Response(e[n]+b"x" if n=="NOTICE.md" else e[n])
        with patch.object(readback.urllib.request,"urlopen",side_effect=corrupt):
            negative.append(reject(lambda:readback.verify(browser,"https://example.invalid/site",d["browser"]["source_revision"]),"public content hash mismatch"))
        receipt={"status":"FINAL_PUBLISHER_REPLAY_ONLY_PASS","publisher_revision":PUBLISHER,
          "publisher_tree":run("git","rev-parse","HEAD^{tree}"),"engineering_tree":r["engineering_tree"],
          "delivery":a["delivery"],"wheel_sha256":{n:x["sha256"] for n,x in d["wheels"].items()},
          "source_sha256":r["source_archive"]["sha256"],"browser_files":len(e),"negative_cases":negative,
          "mock_readback_only":True,"public_source_verified":False,"distribution_authorized":False,"publication_authorized":False,"compiles":0}
        (out/"publisher-replay.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
        (out/"stable-request-review-candidate.json").write_text(json.dumps(a,sort_keys=True,indent=2)+"\n")
        print(receipt["status"],"browser_files",len(e),"negative_cases",len(negative),"delivery_receipt_sha256",a["delivery"]["sha256"],flush=True)
        print("UNSIGNED_OWNER_REVIEW_REQUEST_SHA256",sha((out/"stable-request-review-candidate.json").read_bytes()),flush=True)
        print("PUBLIC_SOURCE_DELIVERY_PENDING",a["source_delivery_url"],a["source_guide_url"],flush=True)

if __name__=="__main__":main()
