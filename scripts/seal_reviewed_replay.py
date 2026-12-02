#!/usr/bin/env python3
"""Aggregate an independently pinned, successful admission replay.

No full acquisition rerun, no compilation and no publication authorization.
A protected caller pins review bytes separately from the replay producer.
The Publisher still rechecks final staged distributions and signed approval.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from release_evidence import canonical,digest,load,require,sha
from release_seal import git_sha,verify_staged_delivery,verify_publisher_partition
from prepare_admitted_release import REPO,PUBLISHER_PATHS,archive,successful_run,read_request,collect_inputs
from release_delivery import stage_delivery

LABELS={"ready","browser","relink","source","recipient","final"}
REPLAY_FIELDS={"schema","status","repository","head_sha","tree_sha","acquisition_policies","assembly","acquisition_pins","ready_request","release_ready_replay_sha256","notice_binding","solver_chain","delivery","assets","wasm","request_sha256","distribution_authorized","publication_authorized","owner_review","protected_seal"}

def validate_review(review,pin):
    require(digest(pin) and sha(canonical(review))==pin,"independent replay review pin")
    require(set(review)=={"schema","mode","version","repository","head_sha","tree_sha","replay","acquisition_pins","final_delivery_sha256"}
            and type(review["schema"]) is int and review["schema"]==1
            and review["mode"]=="reviewed-replay" and review["repository"]==REPO
            and review["version"]=="0.18.2" and git_sha(review["head_sha"]) and git_sha(review["tree_sha"]),
            "reviewed replay scope")
    r=review["replay"]
    require(set(r)=={"artifact_id","run_id","zip_sha256","sha256","producer_head","producer_tree","workflow_id"}
            and all(type(r[k]) is int and r[k]>0 for k in ("artifact_id","run_id","workflow_id"))
            and all(digest(r[k]) for k in ("zip_sha256","sha256"))
            and git_sha(r["producer_head"]) and git_sha(r["producer_tree"])
            and digest(review["final_delivery_sha256"]),"reviewed replay producer pin")
    require(set(review["acquisition_pins"])==LABELS and all(digest(v) for v in review["acquisition_pins"].values()),"reviewed acquisition pins")
    return r

BROWSER_DEV_JOBS = {
    "quprs-core": ("core", "Retain browser core and toolchain evidence"),
    "quprs-gpmc": ("counter", "Retain browser counter and toolchain evidence"),
    "browser-validation": ("validate", "Retain browser validation evidence"),
    "tested-browser-site": ("validate", "Run actions/upload-artifact@v4"),
}
BROWSER_DEV_PREFIX = "Website / Publish Playground / Website / Browser WASM admission / "

def exact_dev_browser(policy, head):
    """Only the exact engineering dev producer may omit the assembly checkout."""
    if policy["head_sha"] != head:
        return False
    require(policy["repository"]==REPO and policy["repository_id"]==1000013052
            and policy["workflow_path"]==".github/workflows/website-deploy.yml"
            and policy["workflow_id"]==425159997 and policy["event"]=="push"
            and policy["run_attempt"]==1,"exact-dev Browser route")
    require(set(policy["required_jobs"])=={BROWSER_DEV_PREFIX+j for j,_ in BROWSER_DEV_JOBS.values()}
            and len(policy["required_jobs"])==3,"exact-dev Browser jobs")
    rows=policy["artifacts"]
    require(len(rows)==4 and {a["name"] for a in rows}==set(BROWSER_DEV_JOBS),"exact-dev Browser inventory")
    for a in rows:
        job,step=BROWSER_DEV_JOBS[a["name"]]
        require(a["job"]==BROWSER_DEV_PREFIX+job and a["upload_step"]==step
                and digest(a["zip_sha256"]),"exact-dev Browser artifact producer")
    return True

def verify_exact_dev_browser_run(policy, head):
    if not exact_dev_browser(policy,head):
        return
    row=successful_run(policy["run_id"],head)
    require(row["id"]==policy["run_id"] and row["workflow_id"]==policy["workflow_id"]
            and row["path"]==policy["workflow_path"] and row["event"]=="push"
            and row["run_attempt"]==policy["run_attempt"] and row["head_branch"]=="dev"
            and row["repository"]["id"]==row["head_repository"]["id"]==policy["repository_id"],
            "exact-dev Browser run identity")

def validate_replay(review,pin,replay,ready,receipts):
    r=validate_review(review,pin)
    require(sha(canonical(replay))==r["sha256"] and set(replay)==REPLAY_FIELDS
            and type(replay["schema"]) is int and replay["schema"]==1
            and replay["status"]=="ASSEMBLY_ADMISSION_REPLAY_VERIFIED_ONLY"
            and replay["repository"]==review["repository"] and replay["head_sha"]==review["head_sha"]
            and replay["tree_sha"]==review["tree_sha"] and replay["distribution_authorized"] is False
            and replay["publication_authorized"] is False and replay["owner_review"]=="PENDING"
            and replay["protected_seal"]=="PENDING","reviewed replay identity")
    require(replay["acquisition_pins"]==review["acquisition_pins"]
            and set(receipts)==set(replay["acquisition_policies"])==LABELS,"acquisition coverage")
    direct=exact_dev_browser(replay["acquisition_policies"]["browser"],review["head_sha"])
    same_head={"ready","browser"} if direct else {"ready"}
    require(set(replay["assembly"])==LABELS-same_head,"assembly coverage")
    ids=set()
    for label,row in receipts.items():
        p=replay["acquisition_policies"][label]
        expected_head=review["head_sha"] if label in same_head else replay["assembly"][label]["head_sha"]
        require(sha(canonical(row))==review["acquisition_pins"][label]
                and row["policy_sha256"]==sha(canonical(p)) and row["status"]=="ACQUIRED_ONLY"
                and row["repository"]==REPO and row["head_sha"]==p["head_sha"]==expected_head
                and row["distribution_authorized"] is False and row["publication_authorized"] is False
                and all(row[k]==p[k] for k in ("run_id","run_attempt","workflow_id")),"acquisition receipt "+label)
        for item in row["artifacts"]:
            require(item["id"] not in ids and digest(item["zip_sha256"]),"duplicate or invalid acquired ID")
            ids.add(item["id"])
    counts={"ready":47,"browser":4 if direct else 5,"relink":1,"source":3,"recipient":6,"final":1}
    require(len(ids)==sum(counts.values()) and {k:len(v["artifacts"]) for k,v in receipts.items()}==counts,"exact acquired inventory")
    if direct:
        rows=receipts["browser"]["artifacts"]
        planned=replay["acquisition_policies"]["browser"]["artifacts"]
        require({(a["id"],a["name"],a["zip_sha256"],a["job"],a["upload_step"]) for a in rows}
                =={(a["id"],a["name"],a["zip_sha256"],a["job"],a["upload_step"]) for a in planned},
                "exact-dev Browser acquisition binding")
    require(sha(canonical(ready))==replay["release_ready_replay_sha256"]
            and ready["status"]=="RELEASE_READY_REPLAY_VERIFIED_ONLY" and ready["revision"]==review["head_sha"]
            and ready["tree"]==review["tree_sha"] and ready["acquisition_sha256"]==review["acquisition_pins"]["ready"]
            and ready["distribution_authorized"] is False and ready["publication_authorized"] is False
            and len(ready["source"])==16 and len(ready["native_chain"]["wheels"])==4
            and sha(canonical(ready["native_chain"]))==ready["native_chain_sha256"],"Ready replay binding")
    a=replay["delivery"]
    require(a["version"]==review["version"] and a["distribution_authorized"] is False and a["publication_authorized"] is False
            and a["delivery"]["sha256"]==review["final_delivery_sha256"]
            and a["request"]["sha256"]==replay["request_sha256"]
            and a["delivery"]["browser_source_revision"]==review["head_sha"]
            and len(replay["notice_binding"])==4 and len(replay["solver_chain"])==4 and len(replay["wasm"])==4,
            "delivery replay coverage")
    def bind(p,label):
        matches=[x for x in receipts[label]["artifacts"] if x["id"]==p["artifact_id"]]
        require(len(matches)==1 and matches[0]["zip_sha256"]==p["zip_sha256"]
                and receipts[label]["run_id"]==p["run_id"],"reviewed distribution producer "+label)
    bind(a["request"],"recipient");bind(a["delivery"],"final");bind(a["crate"],"ready")
    require(a["crate"]["sha256"]==ready["native_chain"]["crate"]["sha256"],"crate binding")
    return a

def git(*args):
    return subprocess.check_output(["git",*args],timeout=120).decode().strip()

def verify_producer(review):
    p=review["replay"]
    row=successful_run(p["run_id"],p["producer_head"])
    require(row["workflow_id"]==p["workflow_id"] and row["path"]==".github/workflows/fixed-host-solver-validation.yml"
            and row["event"]=="push" and row["run_attempt"]==1 and row["head_branch"]=="experiment/v0182-release-assembly",
            "reviewed replay producer route")
    require(git("rev-parse",p["producer_head"]+"^{tree}")==p["producer_tree"]
            and git("rev-parse",review["head_sha"]+"^{tree}")==review["tree_sha"],"producer tree identity")
    subprocess.run(["git","merge-base","--is-ancestor",review["head_sha"],p["producer_head"]],check=True)
    producer_head=git("rev-parse","HEAD")
    require(not git("status","--porcelain","--untracked-files=no"),"dirty publisher checkout")
    subprocess.run(["git","merge-base","--is-ancestor",review["head_sha"],producer_head],check=True)
    return producer_head

def build_receipt(review,pin,replay,ready,receipts,request,delivery,stage,producer_head,producer_tree):
    a=validate_replay(review,pin,replay,ready,receipts)
    require(request["revision"]==review["head_sha"]==request["dev_revision"]
            and request["engineering_tree"]==review["tree_sha"] and request["producer_run"]==receipts["ready"]["run_id"]
            and request["final_smoke_run"]==receipts["recipient"]["run_id"]
            and request["source_relink_run"]==receipts["source"]["run_id"]
            and request["native_relink_run"]==receipts["relink"]["run_id"],"release request producer relation")
    for key,label in (("binding","source"),("source","source"),("relink","relink"),("sdist","ready")):
        p=request["inputs"][key];rows=[x for x in receipts[label]["artifacts"] if x["id"]==p["artifact_id"]]
        require(len(rows)==1 and rows[0]["zip_sha256"]==p["zip_sha256"]
                and a["input_runs"][key]==receipts[label]["run_id"],"reviewed input "+key)
    assets={}
    for name,row in delivery["wheels"].items():
        assets[name]=dict(sha256=row["sha256"],member=["final",a["delivery"]["artifact_id"],"wheels/"+row["platform"]+"/"+name],partition="python")
    s=request["sdist"];assets[s["name"]]=dict(sha256=s["sha256"],member=["ready",request["inputs"]["sdist"]["artifact_id"],s["name"]],partition="python")
    name="quprs-"+review["version"]+".crate";assets[name]=dict(sha256=a["crate"]["sha256"],member=["ready",a["crate"]["artifact_id"],name],partition="native")
    s=request["source_archive"];assets[s["name"]]=dict(sha256=s["sha256"],member=["source",request["inputs"]["source"]["artifact_id"],s["name"]],partition="source")
    for name,h in ((delivery["browser"]["name"],a["delivery"]["browser_sha256"]),("quprs-v"+review["version"]+"-source-delivery.zip",a["delivery"]["guide_sha256"])):
        assets[name]=dict(sha256=h,member=["final",a["delivery"]["artifact_id"],name],partition="source")
    require(len(assets)==9 and set(assets)==set(replay["assets"]),"sealed final inventory")
    for name,row in assets.items():
        partition=row.pop("partition");old=replay["assets"][name]
        require(old=={"sha256":row["sha256"],"bytes":old["bytes"],"partition":partition}
                and type(old["bytes"]) is int and old["bytes"]>0,"replay distribution "+name)
        row["bytes"]=old["bytes"]
    receipt=dict(schema=1,status="ADMISSION_SEALED",repository=REPO,head_sha=review["head_sha"],tree_sha=review["tree_sha"],
                 policy_sha256=pin,acquisition_pins=review["acquisition_pins"],historical=None,
                 components={"release":{"mode":"REVIEWED_REPLAY","replay":review["replay"],
                     "release_ready_replay_sha256":replay["release_ready_replay_sha256"],
                     "final_delivery_sha256":review["final_delivery_sha256"]}},
                 assets=assets,distribution_authorized=False,publication_authorized=False,
                 producer_head=producer_head,producer_tree=producer_tree)
    # Existing Publisher checks every staged byte; no new payload or format.
    from release_seal import verify_staged_assets
    require(verify_staged_assets(receipt,review["version"],stage,list(request["wheels"]))==9,"publisher staging")
    return receipt

def main(review,pin,output,*,candidate_only=False):
    p=validate_review(review,pin);head=verify_producer(review)
    if not candidate_only:
        require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch"
                and os.environ.get("REF_PROTECTED")=="true" and os.environ.get("GITHUB_REF") in ("refs/heads/dev","refs/heads/main")
                and os.environ.get("GITHUB_SHA")==head,"protected replay seal caller")
        changes=set(git("diff","--name-only","--no-renames",review["head_sha"],head).splitlines())
        require(changes<=PUBLISHER_PATHS,"publisher-only descendant")
    with tempfile.TemporaryDirectory(prefix="quprs-reviewed-replay-") as tmp:
        root=Path(tmp);stage=root/"stage"
        with archive(p,root,"replay") as z:
            require(z.testzip() is None and set(z.namelist())=={"admission-replay.json","release-ready-replay.json"}|{n+"-acquisition.json" for n in LABELS},"replay archive inventory")
            replay=load(z.read("admission-replay.json"));ready=load(z.read("release-ready-replay.json"))
            receipts={n:load(z.read(n+"-acquisition.json")) for n in LABELS}
        a=validate_replay(review,pin,replay,ready,receipts)
        verify_exact_dev_browser_run(replay["acquisition_policies"]["browser"],review["head_sha"])
        print("REVIEWED_REPLAY_PIN_PASS",len(receipts),sum(len(x["artifacts"]) for x in receipts.values()),flush=True)
        r,raw=read_request(a,root,return_raw=True)
        collect_inputs(a,r,stage,root)
        (stage/"source/release-request.json").write_bytes(raw)
        successful_run(a["delivery"]["run_id"])
        with archive(a["delivery"],root,"final-delivery") as z:
            d=stage_delivery(a,r,z,stage,review_only=True)
        receipt=build_receipt(review,pin,replay,ready,receipts,r,d,stage,head,git("rev-parse","HEAD^{tree}"))
        # Candidate mode tests the exact existing Publisher interfaces in memory;
        # the persisted candidate has a different status and cannot be published.
        sp=dict(artifact_id=1,run_id=1,zip_sha256="0"*64,sha256=sha(canonical(receipt)),policy_sha256=pin)
        require(verify_staged_delivery(receipt,sp,REPO,review["head_sha"],review["tree_sha"],review["version"],stage,list(r["wheels"]))["assets"]==9,"publisher stage replay")
        for name in ("admission-seal.json","source-guide-url.txt","source-delivery-url.txt"):
            (stage/"source"/name).write_bytes(canonical(receipt)+b"\n" if name=="admission-seal.json" else (a["source_guide_url" if name=="source-guide-url.txt" else "source_delivery_url"]+"\n").encode())
        counts={n:verify_publisher_partition(receipt,sp,REPO,review["version"],stage/n,n) for n in ("python","native","source")}
        require(counts=={"python":5,"native":1,"source":3},"publisher handoff")
        if candidate_only:
            receipt["status"]="ADMISSION_SEAL_CANDIDATE_ONLY"
            try:verify_staged_delivery(receipt,{**sp,"sha256":sha(canonical(receipt))},REPO,review["head_sha"],review["tree_sha"],review["version"],stage,list(r["wheels"]))
            except ValueError:pass
            else:raise AssertionError("candidate accepted by Publisher")
        with output.open("xb") as f:f.write(canonical(receipt)+b"\n")
        print(receipt["status"],sha(canonical(receipt)),"publisher_partitions",counts,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review",type=Path,required=True);parser.add_argument("--review-sha256",required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--candidate-only",action="store_true")
    x=parser.parse_args();main(load(x.review.read_bytes()),x.review_sha256,x.output,candidate_only=x.candidate_only)
