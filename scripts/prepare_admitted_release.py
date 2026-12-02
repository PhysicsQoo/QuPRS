#!/usr/bin/env python3
"""Read-only admission of exact pre-Tag release bytes; no registry credentials."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

REPO="PhysicsQoo/QuPRS"
REQUEST_PATH=Path("releases/stable-request.json")
PUBLISHER_PATHS={
    ".github/workflows/python-publish.yml",
    ".github/workflows/release-artifact-ci.yml",
    "scripts/test_release_ready_policy.js",
    "scripts/prepare_admitted_release.py",
    "releases/stable-request.json",
    "releases/README.md",
    "scripts/release_delivery.py",
    "scripts/release_relink_delta.py",
    "scripts/test_release_relink_delta.py",
    "scripts/produce_release_seal.py",
    "scripts/release_seal.py",
    "scripts/test_produce_release_seal.py",
    "scripts/seal_reviewed_replay.py",
    "scripts/test_release_seal.py",
    ".github/workflows/release-ready-main.yml",
    ".github/workflows/website-publish.yml",
    "scripts/web/publish-stable-pages.sh",
    "scripts/web/verify_public_browser_assets.py",
}
PLATFORMS={"linux-x64","linux-arm64","macos-intel","macos-arm64"}


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def run(*args):
    return subprocess.check_output(args,timeout=180)


def api(path):
    return json.loads(run("gh","api",f"/repos/{REPO}/{path}"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hex_digest(value):
    return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{64}",value) is not None


def read_json(z,name):
    return json.loads(read(z,name))


def read(z,name):
    require(z.namelist().count(name)==1,"missing or duplicate "+name)
    return z.read(name)


def archive(pin,root,label):
    require(type(pin["artifact_id"]) is int and pin["artifact_id"]>0 and hex_digest(pin["zip_sha256"]),"invalid artifact pin "+label)
    endpoint=f"actions/artifacts/{pin['artifact_id']}"
    meta=api(endpoint)
    require(meta["id"]==pin["artifact_id"] and meta["digest"]=="sha256:"+pin["zip_sha256"]
            and not meta["expired"] and meta["workflow_run"]["id"]==pin["run_id"],"artifact metadata "+label)
    path=root/(label+".zip")
    with path.open("wb") as f:
        subprocess.run(["gh","api",f"/repos/{REPO}/{endpoint}/zip"],stdout=f,check=True,timeout=180)
    with path.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest()==pin["zip_sha256"],"artifact digest "+label)
    z=zipfile.ZipFile(path)
    require(len(z.namelist())==len(set(z.namelist())),"duplicate ZIP entries")
    return z


def successful_run(run_id,expected_head=None):
    r=api(f"actions/runs/{run_id}")
    require(r["repository"]["full_name"]==REPO and r["head_repository"]["full_name"]==REPO
            and r["status"]=="completed" and r["conclusion"]=="success","unadmitted producer run")
    if expected_head:
        require(r["head_sha"]==expected_head,"producer head")
    return r


def approval(path):
    require(path.is_file() and not path.is_symlink(),"RAWMOCS_NATIVE_DISTRIBUTION_HOLD: explicit owner request absent")
    a=json.loads(path.read_text())
    require(a.get("distribution_authorized") is True and a.get("publication_authorized") is True
            and a.get("license_review")=="PASS" and a.get("corresponding_source_review")=="PASS"
            and a.get("relink_review")=="PASS","RAWMOCS_NATIVE_DISTRIBUTION_HOLD: review not approved")
    require(isinstance(a.get("review_reference"),str) and a["review_reference"].strip(),"review reference missing")
    require(re.fullmatch(r"\d+\.\d+\.\d+",a["version"]) is not None,"stable version required")
    # Historical signed releases predate the seal format; new releases cannot
    # fall back to that format when a seal is absent.
    if tuple(map(int, a["version"].split("."))) >= (0, 18, 2) or "admission_seal" in a:
        seal_pin = a.get("admission_seal")
        require(isinstance(seal_pin, dict) and set(seal_pin) == {"artifact_id", "run_id", "zip_sha256", "sha256", "policy_sha256"}
                and all(type(seal_pin[k]) is int and seal_pin[k] > 0 for k in ("artifact_id", "run_id"))
                and all(hex_digest(seal_pin[k]) for k in ("zip_sha256", "sha256", "policy_sha256")), "approved admission seal required")
    require(hex_digest(a["request"]["sha256"]) and hex_digest(a["crate"]["sha256"]),"request/crate digest")
    require(re.fullmatch(r"\d+\.\d+\.\d+",a["crate"]["rust_toolchain"]) is not None,"exact Rust toolchain required")
    require(a["source_delivery_url"].startswith("https://"),"public HTTPS source delivery required")
    require(set(a["input_runs"])=={"binding","source","relink","sdist"},"input run inventory")
    d=a["delivery"]
    require(all(hex_digest(d[k]) for k in ("sha256","browser_sha256","guide_sha256")),"delivery digest")
    require(re.fullmatch(r"[a-f0-9]{40}",d["browser_source_revision"]) is not None,"browser source revision")
    require(a["source_guide_url"].startswith("https://"),"public HTTPS source guide required")
    if "external_relink_delta_sha256" in d:
        require(hex_digest(d["external_relink_delta_sha256"]),"external relink delta review pin")
    return a


def source_delivery(url,expected):
    req=urllib.request.Request(url,headers={"User-Agent":"QuPRS release source admission"})
    with urllib.request.urlopen(req,timeout=45) as response:
        require(response.status==200 and response.geturl().startswith("https://"),"source delivery inaccessible")
        digest=hashlib.sha256()
        total=0
        while chunk:=response.read(1024*1024):
            total+=len(chunk)
            require(total<=1024**3,"source delivery exceeds bound")
            digest.update(chunk)
    require(digest.hexdigest()==expected,"public source delivery digest mismatch")


def check_tree(a,r):
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REF")==f"refs/tags/v{a['version']}","not trusted version tag")
    head=run("git","rev-parse","HEAD").decode().strip()
    require(head==os.environ["GITHUB_SHA"],"tag checkout mismatch")

    check_source_scope(a,r,head)


def check_source_scope(a,r,head):
    require(run("git","rev-parse",r["revision"]+"^{tree}").decode().strip()==r["engineering_tree"],"engineering tree mismatch")
    subprocess.run(["git","merge-base","--is-ancestor",r["revision"],head],check=True)
    changes=set(run("git","diff","--name-only","--no-renames",r["revision"],head).decode().splitlines())
    require(changes<=PUBLISHER_PATHS,"unadmitted source change: "+str(changes-PUBLISHER_PATHS))
    expected=a["publisher_files"]
    require(set(expected)==changes-{str(REQUEST_PATH)},"publisher file scope mismatch")
    for p,h in expected.items():
        require(hex_digest(h) and Path(p).is_file() and sha(Path(p).read_bytes())==h,"publisher file digest "+p)


def read_request(a,root,return_raw=False,archive_reader=archive):
    successful_run(a["request"]["run_id"])
    with archive_reader(a["request"],root,"request") as z:
        data=read(z,f"v{a['version']}-release-request-candidate.json")
        require(sha(data)==a["request"]["sha256"],"reviewed request digest")
        r=json.loads(data)
    require(r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY" and r["version"]==a["version"]
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,"request status")
    return (r, data) if return_raw else r


def collect_inputs(a,r,out,root,archive_reader=archive):
    """Verify and stage bytes only; this does not confer publication authority."""
    successful_run(r["producer_run"],r["revision"])
    successful_run(r["final_smoke_run"])
    successful_run(r["source_relink_run"])
    # Request pins input ZIP bytes. Their producer run IDs are also checked.
    pins=r["inputs"]
    require(set(pins)=={"binding","source","relink","sdist"},"request input set")
    pins={k:{**v,"run_id":a["input_runs"][k]} for k,v in pins.items()}
    require(pins["sdist"]["run_id"]==r["producer_run"] and pins["source"]["run_id"]==r["source_relink_run"] and pins["relink"]["run_id"]==r.get("native_relink_run",r["source_relink_run"]),"producer run mapping")
    successful_run(pins["relink"]["run_id"])
    successful_run(pins["binding"]["run_id"])
    dist=out/"python";native=out/"native";source=out/"source"
    for p in (dist,native,source):
        p.mkdir(parents=True)
    with archive_reader(pins["binding"],root,"binding") as z:
        b=read_json(z,"versioned-binding.json")
        require(b["tree"]==r["engineering_tree"] and not b["errors"],"binding tree")
        require({x["platform"] for x in r["wheels"].values()}==PLATFORMS and len(r["wheels"])==4,"wheel inventory")
        for name,row in r["wheels"].items():
            require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
            data=read(z,row["platform"]+"/"+name)
            require(sha(data)==row["sha256"],"wheel SHA256 "+name)
            (dist/name).write_bytes(data)
    with archive_reader(pins["sdist"],root,"sdist") as z:
        name=r["sdist"]["name"]
        require(name==f"quprs-{a['version']}.tar.gz","sdist filename")
        data=read(z,name)
        require(sha(data)==r["sdist"]["sha256"],"sdist digest")
        (dist/name).write_bytes(data)
    with archive_reader(pins["source"],root,"source") as z:
        name=r["source_archive"]["name"]
        require(name==f"quprs-v{a['version']}-source-only-candidate.tar.gz","source name")
        data=read(z,name)
        require(sha(data)==r["source_archive"]["sha256"],"source archive digest")
        (source/name).write_bytes(data)
    with archive_reader(pins["relink"],root,"relink") as z:
        receipt=read_json(z,"relink-witness.json")
        require(receipt["tree"]==r["engineering_tree"] and receipt["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and receipt["modified_wheel_distributed"] is False,"relink witness")
    successful_run(a["crate"]["run_id"])
    with archive_reader(a["crate"],root,"crate") as z:
        receipt=read_json(z,"crate-admission.json")
        name=f"quprs-{a['version']}.crate"
        require(receipt["status"]=="CRATE_ADMISSION_PASS" and receipt["tree"]==r["engineering_tree"]
                and receipt["version"]==a["version"] and receipt["rust_toolchain"]==a["crate"]["rust_toolchain"]
                and receipt["sha256"]==a["crate"]["sha256"],"crate receipt")
        data=read(z,name)
        require(sha(data)==a["crate"]["sha256"],"crate digest")
        (native/name).write_bytes(data)
        (native/"SHA256SUMS").write_text(sha(data)+"  "+name+"\n")
        (native/"rust-toolchain.txt").write_text(receipt["rust_toolchain"]+"\n")
    (source/"release-request.json").write_text(json.dumps(r,sort_keys=True,indent=2)+"\n")


def verify_seal_producer(pin,receipt):
    row=successful_run(pin["run_id"])
    if receipt["components"].get("release",{}).get("mode")=="REVIEWED_REPLAY":
        require(row["event"]=="workflow_dispatch" and row["path"]==".github/workflows/release-ready-main.yml"
                and row["head_branch"] in ("dev","main") and row["head_sha"]==receipt["producer_head"],
                "reviewed replay seal must originate from protected workflow")
        require(run("git","rev-parse",receipt["producer_head"]+"^{tree}").decode().strip()==receipt["producer_tree"],
                "reviewed replay seal producer tree")
        subprocess.run(["git","merge-base","--is-ancestor",receipt["producer_head"],"HEAD"],check=True)
    return row


def prepare(a,out,root):
    r,raw=read_request(a,root,return_raw=True)
    check_tree(a,r)
    collect_inputs(a,r,out,root)
    (out/"source"/"release-request.json").write_bytes(raw)
    from release_delivery import stage_delivery
    successful_run(a["delivery"]["run_id"])
    with archive(a["delivery"],root,"final-delivery") as z:
        stage_delivery(a,r,z,out)
    source=out/"source"
    if "admission_seal" in a:
        from release_evidence import load, canonical
        from release_seal import verify_staged_delivery
        pin = a["admission_seal"]
        successful_run(pin["run_id"])
        with archive(pin, root, "admission-seal") as z:
            require(z.namelist() == ["admission-seal.json"], "seal archive inventory")
            receipt = load(read(z, "admission-seal.json"))
        verify_seal_producer(pin,receipt)
        result = verify_staged_delivery(receipt, pin, REPO, r["revision"], r["engineering_tree"],
                                        a["version"], out, list(r["wheels"]))
        (source / "admission-seal.json").write_bytes(canonical(receipt) + b"\n")
        print(result["status"], result["seal_sha256"], flush=True)
    source_delivery(a["source_delivery_url"],r["source_archive"]["sha256"])
    source_delivery(a["source_guide_url"],a["delivery"]["guide_sha256"])
    (source/"source-guide-url.txt").write_text(a["source_guide_url"]+"\n")
    (source/"source-delivery-url.txt").write_text(a["source_delivery_url"]+"\n")
    print("EXACT_RELEASE_ARTIFACT_ADMISSION_PASS",r["engineering_tree"],flush=True)



def verify_handoff(a, partition, directory, root):
    """Recheck approved bytes after transport; no mutation or new approval."""
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REF")==f"refs/tags/v{a['version']}"
            and run("git","rev-parse","HEAD").decode().strip()==os.environ["GITHUB_SHA"], "publisher tag checkout")
    if "admission_seal" not in a:
        # The approval parser rejects missing seals for all new versions.
        print("LEGACY_RELEASE_HANDOFF", a["version"], flush=True)
        return
    from release_evidence import load
    from release_seal import verify_publisher_partition
    pin=a["admission_seal"]
    successful_run(pin["run_id"])
    with archive(pin,root,"admission-seal") as z:
        require(z.namelist()==["admission-seal.json"],"seal archive inventory")
        receipt=load(read(z,"admission-seal.json"))
    verify_seal_producer(pin,receipt)
    count=verify_publisher_partition(receipt,pin,REPO,a["version"],directory,partition)
    if partition=="native":
        name=f"quprs-{a['version']}.crate"
        require((directory/"SHA256SUMS").read_text()==a["crate"]["sha256"]+"  "+name+"\n"
                and (directory/"rust-toolchain.txt").read_text()==a["crate"]["rust_toolchain"]+"\n"
                and receipt["assets"][name]["sha256"]==a["crate"]["sha256"],"native handoff metadata")
    if partition=="source":
        from release_evidence import canonical
        require(sha((directory/"release-request.json").read_bytes())==a["request"]["sha256"]
                and sha((directory/"final-delivery-candidate.json").read_bytes())==a["delivery"]["sha256"]
                and sha(canonical(load((directory/"admission-seal.json").read_bytes())))==pin["sha256"]
                and (directory/"source-guide-url.txt").read_text()==a["source_guide_url"]+"\n"
                and (directory/"source-delivery-url.txt").read_text()==a["source_delivery_url"]+"\n",
                "source handoff metadata")
    print("SEALED_PUBLISHER_HANDOFF_PASS", partition, count, flush=True)


def main():
    a=approval(REQUEST_PATH)
    with tempfile.TemporaryDirectory() as tmp:
        if len(sys.argv)==4 and sys.argv[1]=="--verify-handoff":
            require(sys.argv[2] in ("python","native","source"),"publisher partition")
            verify_handoff(a,sys.argv[2],Path(sys.argv[3]).absolute(),Path(tmp))
        else:
            require(len(sys.argv)==2,"usage: prepare_admitted_release.py OUTPUT | --verify-handoff PARTITION DIRECTORY")
            prepare(a,Path(sys.argv[1]).resolve(),Path(tmp))


if __name__=="__main__":
    main()
