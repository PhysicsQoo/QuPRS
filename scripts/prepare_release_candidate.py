#!/usr/bin/env python3
"""Connect already validated release artifacts; no publication authority."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

from prepare_admitted_release import (REPO, REQUEST_PATH, api, approval, archive,
    resolve_artifact_pin, require, sha, current_rebuild_run, REBUILD_PREFIX, optional_api, hex_digest)
from release_delivery import entries, check_site, prepare_browser_recipient, assemble_delivery, safe
from release_relink_delta import (PROOF, PLATFORMS, encode, file_sha, version_key,
    load_history, check_delta_pin, public_asset, bind_external_wheels, assemble_source_candidate)
from release_version import verify_source

BROWSER_PREFIX="Website / Publish Playground / Website / Browser WASM admission / "
PACKAGE_NAMES=("all-builds-dist-sdist","quprs-native-rust-source-candidate","quprs-native-crate-candidate")
RUNNERS=("ubuntu-latest","ubuntu-24.04-arm","macos-15-intel","macos-15")


def git(*args):
    return subprocess.check_output(["git",*args],text=True,timeout=120).strip()


def identity():
    version,_=verify_source()
    return version,git("rev-parse","HEAD"),git("rev-parse","HEAD^{tree}")


def browser_pins(run, revision, *, fallback=False):
    require(run["repository"]["full_name"]==run["head_repository"]["full_name"]==REPO
            and run["head_sha"]==revision,"Browser producer source")
    run_id=run["id"]
    if fallback:
        if os.environ.get("QUPRS_TAG_REBUILD")=="true":
            current_rebuild_run(run,revision)
            prefix=REBUILD_PREFIX+"Release Browser / "
        else:
            require(run_id==int(os.environ["GITHUB_RUN_ID"]) and
                    run["path"]==".github/workflows/release-ready-main.yml" and
                    run["event"]=="pull_request" and run["head_branch"]=="dev","fallback producer")
            prefix="Release Browser / "
    else:
        require(run["path"]==".github/workflows/website-deploy.yml" and
                run["event"]=="push" and run["head_branch"]=="dev","Browser producer workflow")
        prefix=BROWSER_PREFIX
    jobs=api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    require(jobs["total_count"]==len(jobs["jobs"]),"incomplete Browser job inventory")
    for name in ("core","validate"):
        rows=[j for j in jobs["jobs"] if j["name"]==prefix+name]
        require(len(rows)<=1,"ambiguous Browser producer job")
        if not rows or rows[0]["status"]!="completed" or rows[0]["conclusion"]!="success":
            return None
    pins={n:resolve_artifact_pin(run_id,n,allow_missing=True) for n in ("quprs-core","tested-browser-site")}
    if not all(pins.values()):
        return None
    return pins


def select_browser(revision):
    # Successful Browser jobs are independent of a later Pages publication.
    for attempt in range(13):
        found=api("actions/workflows/website-deploy.yml/runs?head_sha="+revision+
                  "&event=push&branch=dev&per_page=100")
        require(found["total_count"]==len(found["workflow_runs"]),"incomplete Browser run inventory")
        pending=False
        for run in sorted(found["workflow_runs"],key=lambda x:x["id"],reverse=True):
            pins=browser_pins(run,revision)
            if pins is not None:
                return run["id"]
            pending |= run["status"]!="completed"
        if not pending:
            return None
        if attempt<12:
            time.sleep(10)
    raise ValueError("Existing exact-source Browser producer still pending; do not duplicate it")


def plan():
    version,revision,tree=identity()
    previous=approval(REQUEST_PATH)
    require(version_key(version)>=version_key(previous["version"]),"release version went backwards")
    if os.environ.get("QUPRS_TAG_REBUILD")=="true":
        from prepare_admitted_release import signed_review_scope
        signed_review_scope(previous,version,revision)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as f:
            f.write("delivery=true\nbrowser_run=\n")
        print("RELEASE_DELIVERY_PLAN",version,revision,tree,"Tag rebuild",flush=True)
        return
    # The committed request remains a historical review anchor. A normal
    # dev-to-main PR at the already published version must not rebuild delivery.
    import tomllib
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    base=event["pull_request"]["base"]["sha"]
    require(len(base)==40 and all(x in "0123456789abcdef" for x in base),"promotion base")
    base_version=tomllib.loads(git("show",base+":rust/Cargo.toml"))["workspace"]["package"]["version"]
    require(version_key(version)>=version_key(base_version),"release version went backwards")
    # main may already carry an unpublished version after a repair promotion.
    # Only an official public Release (not source-v*, a draft or prerelease)
    # makes delivery unnecessary. Keep the historical review anchor unchanged.
    want=version_key(version)>version_key(previous["version"])
    if want:
        tag="v"+version
        release=optional_api("releases/tags/"+tag)
        if release is not None:
            require(release["tag_name"]==tag and type(release["draft"]) is bool
                    and type(release["prerelease"]) is bool,"official release identity")
            want=release["draft"] or release["prerelease"]
    browser=select_browser(revision) if want else None
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as f:
        f.write("delivery="+str(want).lower()+"\n")
        f.write("browser_run="+str(browser or "")+"\n")
    print("RELEASE_DELIVERY_PLAN",version,revision,tree,"delivery",want,"browser",browser,flush=True)


def original_history(root):
    # Resolve the original witness from the last signed owner's approved delta.
    previous=approval(REQUEST_PATH)
    tag="v"+previous["version"]
    ref=api("git/ref/tags/"+tag)
    require(ref["object"]["type"]=="tag","signed annotated anchor")
    obj=ref["object"]["sha"];commit=api("git/tags/"+obj)["object"]["sha"]
    previous_dir=root/"previous";previous_dir.mkdir()
    old=load_history(tag,commit,obj,previous_dir,include_source=False)
    require(json.loads(old["approval_raw"])==previous,"prior approved request differs from signed release")
    with zipfile.ZipFile(io.BytesIO(old["guide"])) as z:
        guide=entries(z)
    if PROOF in guide:
        _,proof=check_delta_pin(previous,json.loads(old["delivery_raw"]),guide)
        prefix="witness_origin_" if "witness_origin_tag" in proof else "historical_"
        history=load_history(proof[prefix+"tag"],proof[prefix+"commit"],proof[prefix+"tag_object"],root)
    else:
        history=load_history(old["tag"],old["commit"],old["tag_object"],root)
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        require(PROOF not in entries(z),"original witness required; no new recursive chain")
    return history


def extract_artifact(pin, downloads, name, out):
    out.mkdir(parents=True)
    with archive(pin,downloads,name) as z:
        for info in z.infolist():
            p=safe(info.filename)
            require((info.external_attr>>16)&0o170000!=0o120000,"artifact symlink")
            if info.is_dir():
                continue
            dst=out/p;dst.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src,dst.open("xb") as target:
                shutil.copyfileobj(src,target)
    (downloads/(name+".zip")).unlink()


def stage(root, browser_run):
    version,revision,tree=identity()
    require(version_key(version)>version_key(approval(REQUEST_PATH)["version"]),"new release only")
    run=int(os.environ["GITHUB_RUN_ID"])
    require(not root.exists(),"candidate work directory exists");root.mkdir(parents=True)
    downloads=root/"downloads";downloads.mkdir()
    packages=root/"packages";packages.mkdir()
    names=list(PACKAGE_NAMES)+[prefix+runner for runner in RUNNERS for prefix in
        ("all-builds-dist-wheels-","quprs-wheel-linkage-")]
    for name in names:
        extract_artifact(resolve_artifact_pin(run,name),downloads,name,packages/name)
    native=packages/"quprs-native-rust-source-candidate"
    crate=packages/"quprs-native-crate-candidate"
    nr=json.loads((native/"source-candidate.json").read_bytes())
    cr=json.loads((crate/"crate-admission.json").read_bytes())
    require(nr["tree"]==cr["tree"]==tree and nr["revision"]==cr["revision"],"package engineering tree")
    wheel,=list((packages/"all-builds-dist-wheels-ubuntu-latest").glob("*.whl"))
    relink=root/"relink"
    # The one modified native witness is temporary and never distributed.
    subprocess.run([sys.executable,"scripts/verify_native_relink.py",
        "--source",str(native/nr["archive"]["name"]),"--receipt",str(native/"source-candidate.json"),
        "--wheel",str(wheel),"--linkage",str(packages/"quprs-wheel-linkage-ubuntu-latest/registry-notice-receipt.json"),
        "--tree",tree,"--out",str(relink)],check=True,timeout=1500)
    anchor=root/"history";anchor.mkdir()
    history=original_history(anchor)
    old=json.loads(history["delivery_raw"])
    release=api("releases/tags/"+history["tag"])
    for name,row in old["wheels"].items():
        public_asset(release,history["tag"],name,row["sha256"],anchor)
    dist=root/"binding"
    binding=bind_external_wheels(history,version,tree,revision,packages,native,anchor,dist)
    assemble_source_candidate(history,version,tree,dist/"versioned-binding.json",dist,
                              native,crate,relink,root/"source")
    for row in binding["wheels"]:
        dest=dist/row["platform"];dest.mkdir()
        (dist/row["wheel"]).rename(dest/row["wheel"])
    br=api(f"actions/runs/{browser_run}")
    pins=browser_pins(br,revision,fallback=browser_run==run)
    require(pins is not None,"selected Browser evidence unavailable")
    for name,pin in pins.items():
        with archive(pin,downloads,name):
            pass
    prior=public_asset(release,history["tag"],old["browser"]["name"],old["browser"]["sha256"],anchor)
    oldsite=check_site(prior.read_bytes(),old)
    source=root/"source"/("quprs-v"+version+"-source-only-candidate.tar.gz")
    prepare_browser_recipient(history,oldsite,source,downloads/"tested-browser-site.zip",
                              downloads/"quprs-core.zip",Path.cwd(),root/"browser")
    # Reuse the already downloaded historical bytes in finalize.
    (anchor/"approved-request.json").write_bytes(history["approval_raw"])
    (root/"stage.json").write_bytes(encode({
        "version":version,"revision":revision,"tree":tree,"run":run,"browser_run":browser_run,
        "browser_inputs":pins,"history":{k:history[k] for k in ("tag","commit","tag_object")},
        "historical_source_name":history["source"].name,"producer_revision":nr["revision"],
        "sdist":nr["sdist"],"crate":{"sha256":cr["sha256"],"rust_toolchain":cr["rust_toolchain"]}}))
    print("RELEASE_INPUTS_STAGED",version,tree,flush=True)


def uploaded_pin(run,name):
    # Native upload outputs refer to this job's newly created artifact, without
    # depending on immediate list API visibility. Admission verifies the pin.
    require(run==int(os.environ["GITHUB_RUN_ID"]),"upload run identity")
    artifact_id=int(os.environ[name.upper()+"_ARTIFACT_ID"])
    digest=os.environ[name.upper()+"_ARTIFACT_DIGEST"].removeprefix("sha256:")
    require(artifact_id>0 and hex_digest(digest),"invalid upload artifact output")
    return {"artifact_id":artifact_id,"run_id":run,"zip_sha256":digest}


def make_request(stage, binding, source, offline, tested, prepared, pins):
    from release_relink_delta import source_inventory
    version=stage["version"];tree=stage["tree"];revision=stage["revision"];run=stage["run"]
    require(binding["tree"]==tree and binding["revision"]==revision and
            binding["status"]=="VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY" and not binding["errors"] and
            binding["distribution_authorized"] is False and binding["publication_authorized"] is False,
            "current binding")
    rows={row["wheel"]:{"platform":row["platform"],"sha256":row["staged_wheel_sha256"],
                       "original_sha256":row["versioned_wheel"]} for row in binding["wheels"]}
    require(len(rows)==len(binding["wheels"])==4 and {r["platform"] for r in rows.values()}==PLATFORMS,
            "current wheel inventory")
    require(set(pins)=={"binding","source","relink"} and all(p["run_id"]==run for p in pins.values()),
            "same-run candidate artifacts")
    require(source.name=="quprs-v"+version+"-source-only-candidate.tar.gz","source filename")
    source_sha=file_sha(source)
    m,_=source_inventory(source,source_sha,tree)
    require(m["revision"]==revision and m["staged_wheels"]=={r["platform"]:r["sha256"] for r in rows.values()}
            and binding["sdist_sha256"]==stage["sdist"]["sha256"],"source binding")
    off=json.loads(offline)
    require(off["engineering_tree"]==tree and off["source_revision"]==revision and
            off["source_archive_sha256"]==source_sha and off["native_source_sha256"]==m["rust_source_sha256"] and
            off["status"]=="V"+version.replace(".","")+"_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS" and
            off["distribution_authorized"] is False and off["publication_authorized"] is False,"offline receipt")
    return {"schema":1,"status":"RELEASE_REQUEST_CANDIDATE_ONLY","version":version,
        "revision":revision,"dev_revision":revision,"engineering_tree":tree,
        "producer_run":run,"producer_revision":stage["producer_revision"],
        "final_smoke_run":run,"source_relink_run":run,"native_relink_run":run,
        "inputs":{k:{"artifact_id":v["artifact_id"],"zip_sha256":v["zip_sha256"]} for k,v in pins.items()},
        "wheels":rows,"sdist":stage["sdist"],"source_archive":{"name":source.name,"sha256":source_sha},
        "offline_source_browser_receipt_sha256":sha(offline),"tested_browser_zip_sha256":file_sha(tested),
        "prepared_browser_zip_sha256":file_sha(prepared),"browser_producer_run":stage["browser_run"],
        "browser_inputs":stage["browser_inputs"],"distribution_authorized":False,"publication_authorized":False,
        "required_before_publication":["source delivery review","public corresponding source","explicit owner approval"]}


def finalize(root):
    s=json.loads((root/"stage.json").read_bytes())
    version,revision,tree=identity()
    require((version,revision,tree,int(os.environ["GITHUB_RUN_ID"]))==
            (s["version"],s["revision"],s["tree"],s["run"]),"candidate staging identity")
    pins={n:uploaded_pin(s["run"],n) for n in ("binding","source","relink")}
    binding=json.loads((root/"binding/versioned-binding.json").read_bytes())
    source=root/"source"/("quprs-v"+version+"-source-only-candidate.tar.gz")
    offline=root/"browser/offline"
    tested=root/"downloads/tested-browser-site.zip";prepared=root/"browser/prepared-browser.zip"
    r=make_request(s,binding,source,(offline/"offline-source-browser-replay.json").read_bytes(),tested,prepared,pins)
    anchor=root/"history";h=s["history"]
    history={**h,"approval_raw":(anchor/"approved-request.json").read_bytes(),
        "request_raw":(anchor/"release-request.json").read_bytes(),
        "delivery_raw":(anchor/"final-delivery-candidate.json").read_bytes(),
        "guide":(anchor/("quprs-"+h["tag"]+"-source-delivery.zip")).read_bytes(),
        "source":anchor/s["historical_source_name"]}
    dist=root/"bound-flat";dist.mkdir()
    for name,row in r["wheels"].items():
        require(Path(name).name==name,"wheel filename")
        (dist/name).symlink_to(root/"binding"/row["platform"]/name)
    raw=encode(r)
    assemble_delivery(history,raw,dist,source,root/"relink/relink-witness.json",
                      offline,tested,prepared,root/"delivery")
    (root/"request").mkdir()
    (root/"request"/("v"+version+"-release-request-candidate.json")).write_bytes(raw)
    print("RELEASE_REQUEST_CANDIDATE_ONLY",sha(raw),flush=True)


def review_summary(root):
    s=json.loads((root/"stage.json").read_bytes());version=s["version"]
    rpath=root/"request"/("v"+version+"-release-request-candidate.json")
    dpath=root/"delivery/final-delivery-candidate.json"
    r=json.loads(rpath.read_bytes());d=json.loads(dpath.read_bytes());v=d["delivery"]
    draft={"version":version,"license_review":"PENDING","corresponding_source_review":"PENDING",
        "relink_review":"PENDING","distribution_authorized":False,"publication_authorized":False,"review_reference":"",
        "request":{**uploaded_pin(s["run"],"request"),"sha256":file_sha(rpath)},
        "crate":s["crate"],"delivery":{**uploaded_pin(s["run"],"delivery"),"sha256":file_sha(dpath),
            "guide_sha256":v["guide_sha256"],"browser_sha256":d["browser"]["sha256"],
            "browser_source_revision":s["revision"],"external_relink_delta_sha256":v["external_relink_delta_sha256"]},
        "input_runs":{k:s["run"] for k in r["inputs"]},"publisher_files":{},
        "source_delivery_url":v["source_url"],"source_guide_url":v["guide_url"]}
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as f:
        f.write("\n### Review-only stable request (not authorized)\n\n")
        f.write("Exact producer pins; source review and explicit owner approval remain required.\n\n")
        f.write("".join("    "+line+"\n" for line in encode(draft).decode().splitlines()))


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="plan":
        plan()
    elif mode=="stage":
        stage(Path(sys.argv[2]).resolve(),int(sys.argv[3]))
    elif mode=="finalize":
        finalize(Path(sys.argv[2]).resolve())
    elif mode=="summary":
        review_summary(Path(sys.argv[2]).resolve())
    else:
        raise ValueError("unknown candidate mode "+mode)
