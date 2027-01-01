#!/usr/bin/env python3
"""Admit exact reviewed pre-Tag release bytes; no registry credentials."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
import zipfile

from release_version import python_from_cargo, version_key

REPO="PhysicsQoo/QuPRS"
REQUEST_PATH=Path("releases/stable-request.json")
PUBLISHER_PATHS={
    ".github/workflows/python-publish.yml",
    ".github/workflows/release-ready-main.yml",
    ".github/workflows/release-artifact-ci.yml",
    "scripts/test_release_ready_policy.js",
    "scripts/prepare_admitted_release.py",
    "releases/stable-request.json",
    "releases/README.md",
    "scripts/release_delivery.py",
    "scripts/release_relink_delta.py",
    "scripts/test_release_relink_delta.py",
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
    meta=optional_api(endpoint)
    if meta is None:
        raise CandidateUnavailable("artifact disappeared: "+label)
    require(meta["id"]==pin["artifact_id"] and meta["workflow_run"]["id"]==pin["run_id"]
            and type(meta["expired"]) is bool,"artifact identity "+label)
    if meta["expired"]:
        raise CandidateUnavailable("artifact expired: "+label)
    require(meta["digest"]=="sha256:"+pin["zip_sha256"],"artifact metadata digest "+label)
    path=root/(label+".zip")
    # Retry only read-only downloads, never an upload. A repeated known
    # unavailable/corrupt artifact may select the existing Tag build gate.
    for attempt in range(3):
        failure=None
        try:
            with path.open("wb") as f:
                result=subprocess.run(["gh","api",f"/repos/{REPO}/{endpoint}/zip"],
                                      stdout=f,stderr=subprocess.PIPE,timeout=180)
            if result.returncode:
                error=result.stderr.decode(errors="replace")
                if re.search(r"\(HTTP (404|410)\)",error):
                    failure=CandidateUnavailable("artifact download unavailable: "+label)
                elif re.search(r"\(HTTP (408|429|5[0-9][0-9])\)",error):
                    failure=subprocess.CalledProcessError(result.returncode,result.args,stderr=result.stderr)
                else:
                    result.check_returncode()
            else:
                with path.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()!=pin["zip_sha256"]:
                        failure=CandidateUnavailable("artifact download digest mismatch: "+label)
        except subprocess.TimeoutExpired as exc:
            failure=exc
        if failure is None:
            z=zipfile.ZipFile(path)
            if len(z.namelist())!=len(set(z.namelist())):
                z.close()
                raise ValueError("duplicate ZIP entries")
            return z
        path.unlink(missing_ok=True)
        if attempt==2:
            raise failure
        print("Retrying read-only artifact download",label,attempt+1,flush=True)
        time.sleep(2*(attempt+1))
    raise AssertionError("unreachable download retry")

def successful_run(run_id,expected_head=None):
    r=api(f"actions/runs/{run_id}")
    require(r["repository"]["full_name"]==REPO and r["head_repository"]["full_name"]==REPO
            and r["status"]=="completed" and r["conclusion"]=="success","unadmitted producer run")
    if expected_head:
        require(r["head_sha"]==expected_head,"producer head")
    return r



def require_release_ready(r,producer,*,jobs=None,allow_delivery_skip=False,exact_promotion=False):
    run_id=r["producer_run"]
    require(type(run_id) is int and run_id>0 and producer["id"]==run_id
            and producer["head_sha"]==r["revision"],"untrusted package producer")
    require(producer["path"]==".github/workflows/release-ready-main.yml"
            and producer["event"]=="pull_request" and producer["head_branch"]=="dev",
            "untrusted package producer")
    repo_id=producer["repository"]["id"]
    pulls=producer.get("pull_requests") or []
    if exact_promotion:
        # GitHub's run pull_requests field is mutable: when dev is promoted
        # again it can list the *new* PR/head even on an old immutable run.
        # Only associations with this run's exact revision are relevant.
        pulls=[p for p in pulls if p.get("head",{}).get("sha")==r["revision"]]
    require((exact_promotion and not pulls and
             producer["repository"]["full_name"]==producer["head_repository"]["full_name"]==REPO
             and producer["status"]=="completed" and producer["conclusion"]=="success") or
            (len(pulls)==1 and pulls[0]["base"]["ref"]=="main"
             and pulls[0]["head"]["ref"]=="dev"
             and pulls[0]["head"]["sha"]==r["revision"]
             and pulls[0]["head"]["repo"]["id"]==repo_id
             and pulls[0]["base"]["repo"]["id"]==repo_id),"package producer PR provenance")
    if jobs is None:
        jobs=api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    required=[j for j in jobs["jobs"] if j["name"]=="Release-Ready / Required"]
    require(jobs["total_count"]==len(jobs["jobs"]) and len(required)==1
            and required[0]["status"]=="completed" and required[0]["conclusion"]=="success"
            and required[0]["run_id"]==run_id,"package producer required check")
    if "browser_producer_run" in r:
        delivery=delivery_job(jobs,required[0],run_id)
        require(r["source_relink_run"]==r["final_smoke_run"]==run_id,
                "release delivery producer required check")
        # Historical producers used a separate delivery job; current Required
        # owns delivery itself and must have executed its final summary step.
        if (allow_delivery_skip and producer.get("status")=="completed"
                and producer.get("conclusion")=="success" and delivery["conclusion"]=="skipped"):
            raise CandidateUnavailable("successful promotion did not prepare delivery")
        require(delivery["conclusion"]=="success","release delivery producer required check")
    return run_id


def delivery_job(jobs,required,run_id):
    """Locate the existing delivery execution in current or historical runs."""
    old=[j for j in jobs["jobs"] if j["name"]=="Release-Ready / Delivery candidate"]
    matrices=[j for j in jobs["jobs"] if j["name"]=="Release-Ready / Matrices"]
    if matrices:
        require(len(matrices)==1 and not old and matrices[0]["run_id"]==run_id
                and matrices[0]["status"]=="completed" and matrices[0]["conclusion"]=="success",
                "release delivery producer required check")
        summary=[s for s in required.get("steps",[])
                 if s["name"]=="Emit exact review-only Stable Request pins"]
        require(len(summary)==1 and summary[0]["status"]=="completed"
                and summary[0]["conclusion"]=="success","release delivery producer required check")
        return required
    require(len(old)==1 and old[0]["status"]=="completed" and old[0]["run_id"]==run_id,
            "release delivery producer required check")
    return old[0]


def resolve_artifact_pin(run_id,name,*,allow_missing=False):
    found=api(f"actions/runs/{run_id}/artifacts?name={name}&per_page=100")
    require(found["total_count"]==len(found["artifacts"]),"incomplete package artifact inventory")
    if allow_missing and not found["artifacts"]:
        return None
    require(len(found["artifacts"])==1,"missing or ambiguous package artifact")
    item=found["artifacts"][0]
    require(item["name"]==name and type(item["expired"]) is bool
            and type(item["id"]) is int and item["id"]>0,"invalid package artifact metadata")
    if allow_missing and item["expired"]:
        return None
    require(not item["expired"],"expired package artifact")
    digest=item.get("digest","")
    require(isinstance(digest,str) and digest.startswith("sha256:")
            and hex_digest(digest.removeprefix("sha256:")),"invalid package artifact metadata")
    return {"artifact_id":item["id"],"run_id":run_id,"zip_sha256":digest.removeprefix("sha256:")}


class CandidateUnavailable(FileNotFoundError):
    """Only an explicitly absent or incompatible reusable candidate is a cache miss."""


def original_delivery_attempt(producer,delivery):
    """Recover the actual successful execution, not the copied rerun job ID."""
    run_id=producer["id"]
    attempt=delivery["run_attempt"]
    require(type(attempt) is int and 0<attempt<=producer["run_attempt"]
            and delivery["run_id"]==run_id and delivery["status"]=="completed"
            and delivery["conclusion"]=="success","invalid release producer attempt")
    if attempt==1:
        return attempt
    fields=("started_at","completed_at","runner_name")
    identity=tuple(delivery.get(k) for k in fields)
    require(all(isinstance(v,str) and v for v in identity),
            "missing delivery execution identity")
    # GitHub can materialize an inherited successful job with a new ID and
    # run_attempt while preserving its original start/end and runner.
    for previous in range(attempt-1,0,-1):
        inventory=api(f"actions/runs/{run_id}/attempts/{previous}/jobs?per_page=100")
        require(inventory["total_count"]==len(inventory["jobs"]),
                "incomplete delivery attempt inventory")
        matches=[j for j in inventory["jobs"] if j["name"]==delivery["name"]]
        require(len(matches)<=1,"ambiguous delivery attempt")
        if not matches:
            break
        job=matches[0]
        require(job["run_id"]==run_id,"delivery attempt run mismatch")
        if job["status"]!="completed" or job["conclusion"]!="success":
            break
        prior=tuple(job.get(k) for k in fields)
        require(all(isinstance(v,str) and v for v in prior),
                "missing historical delivery execution identity")
        if prior!=identity:
            break
        attempt=previous
    return attempt


def discover_candidate(version,head,producer_run_id=None):
    """Find the current merged dev-to-main producer, without granting authority.

    Missing/expired artifacts are distinct from contradictory provenance.
    The caller must still replay content, review scope and publish source.
    """
    version_key(version)
    require(re.fullmatch(r"[a-f0-9]{40}",head) is not None,"candidate identity")
    pulls=api(f"commits/{head}/pulls?per_page=100")
    require(isinstance(pulls,list) and len(pulls)<100,"incomplete merged PR inventory")
    matches=[p for p in pulls if p.get("merged_at") and p.get("merge_commit_sha")==head
             and p["base"]["ref"]=="main" and p["head"]["ref"]=="dev"
             and p["base"]["repo"]["full_name"]==p["head"]["repo"]["full_name"]==REPO]
    require(len(matches)<=1,"ambiguous release promotion")
    if not matches:
        raise CandidateUnavailable("no reusable dev-to-main release promotion")
    pr=matches[0];revision=pr["head"]["sha"]
    require(re.fullmatch(r"[a-f0-9]{40}",revision) is not None,"release promotion revision")
    tree=run("git","rev-parse",head+"^{tree}").decode().strip()
    if run("git","rev-parse",revision+"^{tree}").decode().strip()!=tree:
        raise CandidateUnavailable("previous candidate tree differs from the signed Tag")
    if producer_run_id is not None:
        require(type(producer_run_id) is int and producer_run_id>0,"invalid reviewed producer run")
        selected={"id":producer_run_id}
    else:
        found=api("actions/workflows/release-ready-main.yml/runs?head_sha="+revision+
                  "&event=pull_request&branch=dev&status=success&per_page=100")
        require(found["total_count"]==len(found["workflow_runs"]),"incomplete release producer inventory")
        candidates=[x for x in found["workflow_runs"]
                    if any(p["number"]==pr["number"] for p in x.get("pull_requests") or [])]
        if candidates:
            selected=max(candidates,key=lambda x:x["id"])
        else:
            # GitHub may omit pull_requests on a completed merged PR run.
            # The exact merged dev revision/tree and main-only workflow are known.
            unlinked=[x for x in found["workflow_runs"] if not x.get("pull_requests")]
            require(len(unlinked)<=1,"ambiguous unlinked release producer")
            if not unlinked:
                raise CandidateUnavailable("no successful Release-Ready run for the promotion")
            selected=unlinked[0]
    producer=successful_run(selected["id"],revision)
    associations=[p for p in producer.get("pull_requests") or []
                  if p.get("head",{}).get("sha")==revision]
    require(not associations or (len(associations)==1 and associations[0]["number"]==pr["number"]),
            "release producer PR mismatch")
    run_id=producer["id"]
    jobs=api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    require_release_ready({"producer_run":run_id,"revision":revision,
                           "browser_producer_run":run_id,"source_relink_run":run_id,
                           "final_smoke_run":run_id},producer,jobs=jobs,allow_delivery_skip=True,exact_promotion=True)
    required=next(j for j in jobs["jobs"] if j["name"]=="Release-Ready / Required")
    delivery=delivery_job(jobs,required,run_id)
    attempt=original_delivery_attempt(producer,delivery)
    found=candidate_pins(version,revision,tree,run_id,attempt)
    # Only this trusted merged-PR lookup plus a successful, exact
    # Release-Ready run can attest a non-ancestor squash promotion.
    found["exact_promotion"]={"merged_head":head,"revision":revision,
                              "engineering_tree":tree,"producer_run":run_id}
    return found


def candidate_pins(version,revision,tree,run_id,attempt):
    names={n:f"quprs-release-{n}-{attempt}" for n in ("request","delivery","binding","source","relink")}
    names.update(crate="quprs-native-crate-candidate",sdist="all-builds-dist-sdist")
    # Inspect all metadata before treating any missing artifact as recoverable.
    pins={n:resolve_artifact_pin(run_id,a,allow_missing=True) for n,a in names.items()}
    if any(pin is None for pin in pins.values()):
        raise CandidateUnavailable("release candidate artifact absent or expired: "+
                                ", ".join(n for n,pin in pins.items() if pin is None))
    return {"version":version,"revision":revision,"engineering_tree":tree,
            "producer_run":run_id,"run_attempt":attempt,"pins":pins,
            "distribution_authorized":False,"publication_authorized":False}


def resolve_crate_pin(a,r,producer,verified_run=None):
    """Locate the reviewed crate in its already admitted Release-Ready run."""
    crate=a["crate"]
    location={"artifact_id","run_id","zip_sha256"}
    if location<=crate.keys():
        successful_run(crate["run_id"])
        return crate
    require(not location.intersection(crate),"partial crate artifact pin")
    run_id=verified_run if verified_run is not None else require_release_ready(r,producer)
    return {**crate,**resolve_artifact_pin(run_id,"quprs-native-crate-candidate")}


def stage_sdist(a,r,pin,dist,root):
    name=r["sdist"]["name"]
    require(name==f"quprs-{python_from_cargo(a['version'])}.tar.gz","sdist filename")
    with archive(pin,root,"sdist") as z:
        require(z.namelist()==[name],"sdist archive inventory")
        data=read(z,name)
        require(sha(data)==r["sdist"]["sha256"],"sdist digest")
        (dist/name).write_bytes(data)


def approval(path):
    require(path.is_file() and not path.is_symlink(),"RAWMOCS_NATIVE_DISTRIBUTION_HOLD: explicit owner request absent")
    return validate_approval(json.loads(path.read_text()))


def validate_approval(a):
    require(a.get("distribution_authorized") is True and a.get("publication_authorized") is True
            and a.get("license_review")=="PASS" and a.get("corresponding_source_review")=="PASS"
            and a.get("relink_review")=="PASS","RAWMOCS_NATIVE_DISTRIBUTION_HOLD: review not approved")
    require(isinstance(a.get("review_reference"),str) and a["review_reference"].strip(),"review reference missing")
    version_key(a["version"])
    require(hex_digest(a["request"]["sha256"]) and hex_digest(a["crate"]["sha256"]),"request/crate digest")
    require(re.fullmatch(r"\d+\.\d+\.\d+",a["crate"]["rust_toolchain"]) is not None,"exact Rust toolchain required")
    require(a["source_delivery_url"].startswith("https://"),"public HTTPS source delivery required")
    require(set(a["input_runs"]) in ({"binding","source","relink","sdist"},{"binding","source","relink"}),"input run inventory")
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


def readback_public_source(url,expected):
    """Retry transient public visibility/transport, never conflicting bytes."""
    # RC1 exhausted the former 30s delay window on an already uploaded asset.
    # Bound cumulative retry sleep to 120s, with no delay on a successful GET.
    delays=(2,4,8,16,30,60)
    waited=0
    for attempt in range(len(delays)+1):
        try:
            source_delivery(url,expected)
            return
        except urllib.error.HTTPError as exc:
            if exc.code not in (404,408,429,500,502,503,504) or attempt==len(delays):
                raise
            reason=f"HTTP {exc.code}"
        except (urllib.error.URLError,TimeoutError) as exc:
            if attempt==len(delays):
                raise
            reason=type(exc).__name__
        delay=delays[attempt]
        waited+=delay
        print(f"Retrying public source readback {url.rsplit('/',1)[-1]}: "
              f"{reason}; attempt {attempt+2}/{len(delays)+1}, "
              f"delay {delay}s, cumulative retry sleep {waited}s",flush=True)
        time.sleep(delay)


def optional_api(path):
    """Only a real HTTP 404 is absence; network or permission errors are fatal."""
    result=subprocess.run(["gh","api",f"/repos/{REPO}/{path}"],capture_output=True,text=True,timeout=180)
    if result.returncode:
        if "(HTTP 404)" in result.stderr:
            return None
        result.check_returncode()
    return json.loads(result.stdout)


def reconcile_github_release_assets(release,tag,assets):
    require(release["tag_name"]==tag,"GitHub Release tag identity")
    expected={}
    for p in assets.iterdir():
        require(p.is_file() and not p.is_symlink(),"invalid staged GitHub Release asset")
        with p.open("rb") as stream:
            expected[p.name]=hashlib.file_digest(stream,"sha256").hexdigest()
    require(expected,"empty staged GitHub Release inventory")
    rows=release["assets"]
    actual={row["name"]:row.get("digest") for row in rows}
    require(len(actual)==len(rows) and actual.keys()<=expected.keys(),
            "unexpected GitHub Release assets")
    require(all(digest=="sha256:"+expected[name] for name,digest in actual.items()),
            "existing GitHub Release asset digest conflict")
    return sorted(expected.keys()-actual.keys())


def publish_github_release(assets,notes):
    tag=os.environ["GITHUB_REF_NAME"];head=os.environ["GITHUB_SHA"]
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_EVENT_NAME")=="push"
            and os.environ.get("GITHUB_REF")=="refs/tags/"+tag
            and tag.startswith("v"),
            "not a signed release Tag event")
    version_key(tag[1:])
    prerelease="-" in tag
    release_flags=["--prerelease","--latest=false"] if prerelease else ["--latest"]
    ref=api("git/ref/tags/"+tag)
    require(ref["object"]["type"]=="tag","annotated release Tag required")
    obj=api("git/tags/"+ref["object"]["sha"])
    require(obj["tag"]==tag and obj["object"]["type"]=="commit" and obj["object"]["sha"]==head
            and obj["verification"]["verified"] is True and obj["verification"]["reason"]=="valid",
            "signed release Tag changed")
    release=optional_api("releases/tags/"+tag)
    if release is None:
        run("gh","release","create",tag,*(str(p) for p in sorted(assets.iterdir())),
            "--repo",REPO,"--verify-tag","--title","Release "+tag,"--notes-file",str(notes),*release_flags)
    else:
        require(release["prerelease"] is prerelease,"existing release classification conflict")
        missing=reconcile_github_release_assets(release,tag,assets)
        if missing:
            run("gh","release","upload",tag,*(str(assets/n) for n in missing),"--repo",REPO)
        if release["draft"]:
            run("gh","release","edit",tag,"--repo",REPO,"--draft=false",*release_flags)
    published=api("releases/tags/"+tag)
    require(published["draft"] is False and published["prerelease"] is prerelease
            and not reconcile_github_release_assets(published,tag,assets),
            "incomplete public GitHub Release inventory")
    print("PUBLIC_GITHUB_RELEASE_READBACK_PASS",tag,flush=True)


def ensure_public_source(a,r,source):
    """Publish only the two explicitly reviewed source assets, never overwrite."""
    require(a["distribution_authorized"] is True and a["publication_authorized"] is True
            and all(a[k]=="PASS" for k in ("license_review","corresponding_source_review","relink_review")),
            "explicit current source distribution approval required")
    version=a["version"]; tag="source-v"+version
    head=os.environ["GITHUB_SHA"]
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REF")=="refs/tags/v"+version
            and re.fullmatch(r"[a-f0-9]{40}",head) is not None
            and run("git","rev-parse","HEAD").decode().strip()==head,"not trusted source publication tag")
    names={r["source_archive"]["name"]:(a["source_delivery_url"],r["source_archive"]["sha256"]),
           f"quprs-v{version}-source-delivery.zip":(a["source_guide_url"],a["delivery"]["guide_sha256"])}
    require(set(names)=={f"quprs-v{version}-source-only-candidate.tar.gz",f"quprs-v{version}-source-delivery.zip"},
            "source delivery inventory")
    prefix=f"https://github.com/{REPO}/releases/download/{tag}/"
    require(all(url==prefix+name for name,(url,_) in names.items()),"noncanonical source publication destination")
    for name,(_,digest) in names.items():
        with (source/name).open("rb") as f:
            require(hashlib.file_digest(f,"sha256").hexdigest()==digest,"staged source digest "+name)

    def checked_assets(release):
        require(release["tag_name"]==tag and type(release["draft"]) is bool
                and (release["draft"] or release["prerelease"] is True),
                "source release identity")
        rows=release["assets"]; by_name={row["name"]:row for row in rows}
        require(len(by_name)==len(rows) and set(by_name)<=set(names),"unexpected source release assets")
        for name,row in by_name.items():
            url,digest=names[name]
            require(row.get("state")=="uploaded" and row.get("browser_download_url")==url
                    and row.get("digest")=="sha256:"+digest,"existing source asset identity/digest "+name)
        return set(by_name)

    # Read metadata, not a not-yet-public download URL, to decide whether to
    # create/upload. An anonymous 404 must never imply that an asset is absent.
    release=optional_api("releases/tags/"+tag)
    ref=optional_api("git/ref/tags/"+tag)
    require(ref is None or (ref["object"]["type"]=="commit" and ref["object"]["sha"]==head),
            "existing source tag targets another commit")
    changed=False
    if release is None:
        run("gh","release","create",tag,*(str(source/n) for n in names),"--repo",REPO,
            "--target",head,"--title","Corresponding source for v"+version,
            "--notes","Reviewed corresponding source and rebuild/relink guide only. Not a package release.",
            "--prerelease","--latest=false")
        changed=True
    else:
        require(ref is not None or (release["draft"] is True and release["target_commitish"]==head),
                "source release identity")
        existing=checked_assets(release)
        absent=[str(source/n) for n in names if n not in existing]
        if absent:
            run("gh","release","upload",tag,*absent,"--repo",REPO)
            changed=True
        if release["draft"]:
            run("gh","release","edit",tag,"--repo",REPO,"--draft=false","--prerelease","--latest=false")
            changed=True
    # A complete existing release needs no second metadata lookup. Newly
    # published assets must be read back before checking public availability.
    if changed:
        release=api("releases/tags/"+tag)
        ref=api("git/ref/tags/"+tag)
    require(release["draft"] is False and ref is not None
            and ref["object"]["type"]=="commit" and ref["object"]["sha"]==head,
            "published source release identity")
    require(checked_assets(release)==set(names),"published source asset inventory")
    for url,digest in names.values():
        readback_public_source(url,digest)
    print("PUBLIC_CORRESPONDING_SOURCE_READBACK_PASS",tag,flush=True)


def check_tree(a,r,*,exact_promotion=None):
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REF")==f"refs/tags/v{a['version']}","not trusted version tag")
    head=run("git","rev-parse","HEAD").decode().strip()
    require(head==os.environ["GITHUB_SHA"],"tag checkout mismatch")

    check_source_scope(a,r,head,exact_promotion=exact_promotion)


def check_source_scope(a,r,head,*,exact_promotion=None):
    require(run("git","rev-parse",r["revision"]+"^{tree}").decode().strip()==r["engineering_tree"],"engineering tree mismatch")
    if exact_promotion is None:
        subprocess.run(["git","merge-base","--is-ancestor",r["revision"],head],check=True)
    else:
        # An explicitly reviewed signed tag may refer to the original exact
        # promotion when only the publisher itself needed a repair afterward.
        promotion=a.get("current_review",{}).get("promotion",head)
        require(exact_promotion=={"merged_head":promotion,"revision":r["revision"],
                                 "engineering_tree":r["engineering_tree"],
                                 "producer_run":r["producer_run"]},
                "release request differs from the verified merged promotion")
        require(run("git","rev-parse",promotion+"^{tree}").decode().strip()==r["engineering_tree"],
                "signed squash tag differs from the reviewed engineering tree")
        if promotion!=head:
            subprocess.run(["git","merge-base","--is-ancestor",promotion,head],check=True)
    changes=set(run("git","diff","--name-only","--no-renames",r["revision"],head).decode().splitlines())
    require(changes<=PUBLISHER_PATHS,"unadmitted source change: "+str(changes-PUBLISHER_PATHS))
    expected=a["publisher_files"]
    require(set(expected)==changes-{str(REQUEST_PATH)},"publisher file scope mismatch")
    for p,h in expected.items():
        require(hex_digest(h) and Path(p).is_file() and sha(Path(p).read_bytes())==h,"publisher file digest "+p)


def read_request(a,root):
    successful_run(a["request"]["run_id"])
    with archive(a["request"],root,"request") as z:
        data=read(z,f"v{a['version']}-release-request-candidate.json")
        require(sha(data)==a["request"]["sha256"],"reviewed request digest")
        r=json.loads(data)
    require(r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY" and r["version"]==a["version"]
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,"request status")
    return r


def collect_inputs(a,r,out,root,*,candidate_pins=None):
    """Verify and stage bytes only; this does not confer publication authority."""
    producer=successful_run(r["producer_run"],r["revision"])
    successful_run(r["final_smoke_run"])
    successful_run(r["source_relink_run"])
    # Request pins input ZIP bytes. Their producer run IDs are also checked.
    pins=r["inputs"]
    require(set(pins)==set(a["input_runs"]) and
            set(pins) in ({"binding","source","relink","sdist"},{"binding","source","relink"}),"request input set")
    pins={k:{**v,"run_id":a["input_runs"][k]} for k,v in pins.items()}
    require(pins["source"]["run_id"]==pins["relink"]["run_id"]==r["source_relink_run"],"producer run mapping")
    verified_run=require_release_ready(r,producer,exact_promotion=candidate_pins is not None) if "sdist" not in pins else None
    if "sdist" in pins:
        require(pins["sdist"]["run_id"]==r["producer_run"],"sdist producer run mapping")
    else:
        pins["sdist"]=(candidate_pins["sdist"] if candidate_pins is not None
                       else resolve_artifact_pin(verified_run,"all-builds-dist-sdist"))
    successful_run(pins["binding"]["run_id"])
    dist=out/"python";native=out/"native";source=out/"source"
    for p in (dist,native,source):
        p.mkdir(parents=True)
    with archive(pins["binding"],root,"binding") as z:
        b=read_json(z,"versioned-binding.json")
        require(b["tree"]==r["engineering_tree"] and not b["errors"],"binding tree")
        require({x["platform"] for x in r["wheels"].values()}==PLATFORMS and len(r["wheels"])==4,"wheel inventory")
        for name,row in r["wheels"].items():
            require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
            data=read(z,row["platform"]+"/"+name)
            require(sha(data)==row["sha256"],"wheel SHA256 "+name)
            (dist/name).write_bytes(data)
    stage_sdist(a,r,pins["sdist"],dist,root)
    with archive(pins["source"],root,"source") as z:
        name=r["source_archive"]["name"]
        require(name==f"quprs-v{a['version']}-source-only-candidate.tar.gz","source name")
        data=read(z,name)
        require(sha(data)==r["source_archive"]["sha256"],"source archive digest")
        (source/name).write_bytes(data)
    with archive(pins["relink"],root,"relink") as z:
        receipt=read_json(z,"relink-witness.json")
        require(receipt["tree"]==r["engineering_tree"] and receipt["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and receipt["modified_wheel_distributed"] is False,"relink witness")
    crate_pin=(candidate_pins["crate"] if candidate_pins is not None
               else resolve_crate_pin(a,r,producer,verified_run))
    with archive(crate_pin,root,"crate") as z:
        receipt=read_json(z,"crate-admission.json")
        name=f"quprs-{a['version']}.crate"
        if candidate_pins is not None:
            require(receipt.get("revision")==r["producer_revision"] and
                    hex_digest(receipt.get("sha256")) and
                    re.fullmatch(r"\d+\.\d+\.\d+",receipt.get("rust_toolchain","")) is not None,
                    "current crate identity")
            a["crate"]={"sha256":receipt["sha256"],"rust_toolchain":receipt["rust_toolchain"]}
        require(receipt["status"]=="CRATE_ADMISSION_PASS" and receipt["tree"]==r["engineering_tree"]
                and receipt["version"]==a["version"] and receipt["rust_toolchain"]==a["crate"]["rust_toolchain"]
                and receipt["sha256"]==a["crate"]["sha256"],"crate receipt")
        if "artifact_id" not in a["crate"]:
            require(receipt.get("distribution_authorized") is False
                    and receipt.get("publication_authorized") is False
                    and re.fullmatch(r"[a-f0-9]{40}",receipt.get("revision","")) is not None,
                    "unexpected crate candidate authority or identity")
        data=read(z,name)
        require(sha(data)==a["crate"]["sha256"],"crate digest")
        (native/name).write_bytes(data)
        (native/"SHA256SUMS").write_text(sha(data)+"  "+name+"\n")
        (native/"rust-toolchain.txt").write_text(receipt["rust_toolchain"]+"\n")
    (source/"release-request.json").write_text(json.dumps(r,sort_keys=True,indent=2)+"\n")


def replay_candidate(found,out,root):
    """Use the existing admission replay without a hand-written request.

    No distribution authority is inferred. Public source delivery and a
    signed-tag publication decision remain outside this read-only operation.
    """
    require(found["distribution_authorized"] is False and found["publication_authorized"] is False,
            "candidate discovery cannot authorize publication")
    pins=found["pins"];version=found["version"];run_id=found["producer_run"]
    require(set(pins)=={"request","delivery","binding","source","relink","crate","sdist"}
            and all(p["run_id"]==run_id for p in pins.values()),"candidate pin inventory")
    with archive(pins["request"],root,"request") as z:
        raw=read(z,f"v{version}-release-request-candidate.json")
    r=json.loads(raw)
    require(r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY" and r["version"]==version
            and r["revision"]==r["dev_revision"]==found["revision"]
            and r["engineering_tree"]==found["engineering_tree"]
            and r["producer_run"]==r["final_smoke_run"]==r["source_relink_run"]==r["native_relink_run"]==run_id
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "release candidate request identity")
    require(set(r["inputs"])=={"binding","source","relink"}
            and all(r["inputs"][name]=={k:pins[name][k] for k in ("artifact_id","zip_sha256")}
                    for name in r["inputs"]),"request input pins differ from producer")
    with archive(pins["delivery"],root,"final-delivery") as z:
        delivery_raw=read(z,"final-delivery-candidate.json")
        d=json.loads(delivery_raw);v=d["delivery"]
        prefix=f"https://github.com/{REPO}/releases/download/source-v{version}/"
        require(v["source_url"]==prefix+f"quprs-v{version}-source-only-candidate.tar.gz"
                and v["guide_url"]==prefix+f"quprs-v{version}-source-delivery.zip",
                "candidate source delivery destination")
        require(hex_digest(v["external_relink_delta_sha256"]),"unchanged external relink scope required")
        a={"version":version,"request":{**pins["request"],"sha256":sha(raw)},
           "delivery":{**pins["delivery"],"sha256":sha(delivery_raw),
                       "guide_sha256":v["guide_sha256"],"browser_sha256":d["browser"]["sha256"],
                       "browser_source_revision":found["revision"],
                       "external_relink_delta_sha256":v["external_relink_delta_sha256"]},
           "input_runs":{name:run_id for name in r["inputs"]},"publisher_files":{},
           "source_delivery_url":v["source_url"],"source_guide_url":v["guide_url"],
           "license_review":"PENDING","corresponding_source_review":"PENDING","relink_review":"PENDING",
           "distribution_authorized":False,"publication_authorized":False,"review_reference":""}
        from release_delivery import check_receipt,stage_delivery
        check_receipt(a,r,delivery_raw)
        collect_inputs(a,r,out,root,candidate_pins=pins)
        stage_delivery(a,r,z,out,review_only=True)
    # A draft is convenient for review/recovery, never an approval.
    print(json.dumps(a,sort_keys=True,indent=2),flush=True)
    print("RELEASE_CANDIDATE_REPLAY_PASS_NO_PUBLICATION_AUTHORITY",r["engineering_tree"],flush=True)
    return a


def signed_tag(version,head):
    """Bind the existing owner release intent to the exact verified main tag."""
    tag="v"+version
    require(os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_EVENT_NAME")=="push"
            and os.environ.get("GITHUB_REF")=="refs/tags/"+tag and os.environ.get("GITHUB_SHA")==head,
            "not trusted signed release event")
    # A verified signature alone does not identify the repository owner.
    # GitHub supplies the original push actor even when a job is rerun.
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    repo=event["repository"];owner=repo["owner"];sender=event["sender"]
    require(repo["full_name"]==REPO and event["ref"]=="refs/tags/"+tag
            and type(owner["id"]) is int and owner["id"]>0
            and sender["id"]==owner["id"] and str(owner["id"])==os.environ.get("GITHUB_ACTOR_ID"),
            "signed tag must be pushed by the repository owner")
    obj=run("git","rev-parse","refs/tags/"+tag).decode().strip()
    ref=api("git/ref/tags/"+tag);meta=api("git/tags/"+obj)
    require(ref["object"]["type"]=="tag" and ref["object"]["sha"]==obj==meta["sha"]
            and meta["tag"]==tag and meta["object"]["type"]=="commit" and meta["object"]["sha"]==head
            and meta["verification"]["verified"] is True and meta["verification"]["reason"]=="valid"
            and api("git/ref/heads/main")["object"]["sha"]==head,"signed current main tag required")
    return obj


def scope_document(path,data,version):
    """Normalize only the first-party workspace version in Cargo metadata."""
    doc=tomllib.loads(data.decode())
    if path=="rust/Cargo.toml":
        require(doc["workspace"]["package"]["version"]==version,"workspace version")
        doc["workspace"]["package"]["version"]="QUPRS_VERSION"
    else:
        local={"quprs","quprs-web","quprs_python","QuPRS_cli"}
        for pkg in doc["package"]:
            if "source" not in pkg and pkg["name"] in local:
                require(pkg["version"]==version,"local lockfile version")
                pkg["version"]="QUPRS_VERSION"
    return doc


def require_unchanged_distribution_scope(anchor,head,old_version,version):
    """The signed-tag lane is limited to the existing reviewed dependency scope."""
    changed=run("git","diff","--name-only","--no-renames","-z",anchor,head).decode().split("\0")
    normalizable={"rust/Cargo.toml","rust/Cargo.lock","rust/quprs/Cargo.lock"}
    for path in filter(None,changed):
        name=Path(path).name.lower()
        if path in normalizable:
            require(scope_document(path,run("git","show",anchor+":"+path),old_version)
                    ==scope_document(path,run("git","show",head+":"+path),version),
                    "distribution dependency scope changed: "+path)
        elif (name in {"cargo.toml","cargo.lock","pyproject.toml","uv.lock","package.json",
                       "package-lock.json","pipfile","pipfile.lock","poetry.lock"}
              or name.startswith(("license","notice","copying","copyright","requirements"))
              or name.endswith("-release.txt") or name=="rawmocs-release.json"):
            raise ValueError("distribution scope changed; explicit current review required: "+path)


def current_tag_review(version):
    """Read the optional exact current-version review from the signed tag message."""
    message=run("git","for-each-ref","--format=%(contents)","refs/tags/v"+version).decode()
    if "QuPRS-Reviewed-" not in message:
        return None
    delivery=re.findall(r"^QuPRS-Reviewed-Delivery-SHA256: ([a-f0-9]{64})$",message,re.M)
    promotion=re.findall(r"^QuPRS-Reviewed-Promotion: ([a-f0-9]{40})$",message,re.M)
    producer=re.findall(r"^QuPRS-Reviewed-Run: ([1-9][0-9]*)$",message,re.M)
    require(len(delivery)==len(promotion)==len(producer)==1 and message.count("QuPRS-Reviewed-")==3,
            "malformed or ambiguous current signed review")
    return {"promotion":promotion[0],"delivery_sha256":delivery[0],"producer_run":int(producer[0])}


def bind_current_review(a,r,head,review):
    """Use the same exact receipt and existing publisher-only scope contract."""
    require(a["delivery"]["sha256"]==review["delivery_sha256"],"signed current delivery digest mismatch")
    changes=set(run("git","diff","--name-only","--no-renames",r["revision"],head).decode().splitlines())
    require(changes<=PUBLISHER_PATHS,"unadmitted source change: "+str(changes-PUBLISHER_PATHS))
    a["publisher_files"]={p:sha(Path(p).read_bytes()) for p in changes-{str(REQUEST_PATH)}}
    a["current_review"]=review


def signed_review_scope(previous,version,head):
    """Check owner intent and unchanged reviewed distribution scope before any rebuild."""
    require(version_key(version)>version_key(previous["version"]),"new release version required")
    obj=signed_tag(version,head)
    tag="v"+previous["version"]
    ref=api("git/ref/tags/"+tag)
    require(ref["object"]["type"]=="tag","signed review anchor required")
    old=api("git/tags/"+ref["object"]["sha"])
    anchor=old["object"]["sha"]
    require(old["sha"]==ref["object"]["sha"] and old["tag"]==tag and old["object"]["type"]=="commit"
            and old["verification"]["verified"] is True and old["verification"]["reason"]=="valid"
            and json.loads(run("git","show",anchor+":"+str(REQUEST_PATH)))==previous,
            "historical owner review anchor mismatch")
    subprocess.run(["git","merge-base","--is-ancestor",anchor,head],check=True)
    require_unchanged_distribution_scope(anchor,head,previous["version"],version)
    return obj,tag,anchor


def stage_tag_candidate(previous,version,head,out,root):
    """Consume admitted pre-Tag bytes. Never allocate another test matrix."""
    require(not out.exists(),"admission staging path already exists")
    if version==previous["version"]:
        return prepare(previous,out,root,stage_only=True)
    try:
        a,r=admit_signed_candidate(previous,version,head,out,root)
    except CandidateUnavailable as exc:
        raise CandidateUnavailable(
            "Release-Ready candidate required before Tag publication: "+str(exc)) from exc
    return write_admitted_metadata(a,r,out)


def admit_signed_candidate(previous,version,head,out,root):
    """Signed owner authority still requires exact candidate replay."""
    review=current_tag_review(version)
    if review is None:
        obj,tag,anchor=signed_review_scope(previous,version,head)
        promotion=head
    else:
        require(version_key(version)>version_key(previous["version"]),"new release version required")
        obj=signed_tag(version,head)
        promotion=review["promotion"]
    found=(discover_candidate(version,promotion,review["producer_run"]) if review is not None
           else discover_candidate(version,promotion))
    a=replay_candidate(found,out,root)
    r=json.loads((out/"source"/"release-request.json").read_bytes())
    if review is not None:
        bind_current_review(a,r,head,review)
    check_tree(a,r,exact_promotion=found["exact_promotion"])
    require(sha((out/"source"/"release-request.json").read_bytes())==a["request"]["sha256"],
            "canonical admitted request bytes")
    require(a["distribution_authorized"] is False and a["publication_authorized"] is False
            and all(a[k]=="PENDING" for k in ("license_review","corresponding_source_review","relink_review")),
            "candidate replay cannot grant authority")
    # The unchanged external source/native witness and current native relink,
    # compiler/registry notices and offline Browser receipts were replayed above.
    # This is scoped owner authorization, not independent legal certification.
    a.update(license_review="PASS",corresponding_source_review="PASS",relink_review="PASS",
             distribution_authorized=True,publication_authorized=True,
             review_reference=(f"Signed tag {obj}; exact current review of delivery {review['delivery_sha256']} from {promotion}; exact candidate replay."
                               if review is not None else
                               f"Signed tag {obj}; unchanged reviewed distribution scope from {tag} ({anchor}); exact candidate replay."))
    return validate_approval(a),r


def write_admitted_metadata(a,r,out):
    source=out/"source"
    (source/"source-guide-url.txt").write_text(a["source_guide_url"]+"\n")
    (source/"source-delivery-url.txt").write_text(a["source_delivery_url"]+"\n")
    raw=(json.dumps(a,sort_keys=True,indent=2)+"\n").encode()
    (out/"native"/"stable-request.json").write_bytes(raw)
    return sha(raw)


def complete_admission(a,r,out,*,publish_source):
    source=out/"source"
    if publish_source:
        ensure_public_source(a,r,source)
    else:
        source_delivery(a["source_delivery_url"],r["source_archive"]["sha256"])
        source_delivery(a["source_guide_url"],a["delivery"]["guide_sha256"])
    write_admitted_metadata(a,r,out)
    print("EXACT_RELEASE_ARTIFACT_ADMISSION_PASS",r["engineering_tree"],flush=True)


def verify_staged_tag_provenance(a,r):
    """One admission policy for every consumer of staged signed-release bytes."""
    exact_promotion=None
    if version_key(a["version"])>version_key(approval(REQUEST_PATH)["version"]):
        head=os.environ["GITHUB_SHA"]
        signed_tag(a["version"],head)
        review=a.get("current_review")
        if review is not None:
            require(current_tag_review(a["version"])==review and
                    a["delivery"]["sha256"]==review["delivery_sha256"],"signed current review mismatch")
        found=(discover_candidate(a["version"],review["promotion"],review["producer_run"]) if review else
               discover_candidate(a["version"],head))
        exact_promotion=found["exact_promotion"]
    check_tree(a,r,exact_promotion=exact_promotion)
    return exact_promotion is not None


def publish_staged_source(out,expected):
    """Publish only the exact admitted source handed off by the current run."""
    from release_delivery import check_receipt
    path=out/"native"/"stable-request.json"
    require(hex_digest(expected) and sha(path.read_bytes())==expected,"staged admission digest")
    a=approval(path)
    source=out/"source"
    raw=(source/"release-request.json").read_bytes()
    require(sha(raw)==a["request"]["sha256"],"staged request digest")
    r=json.loads(raw)
    require(r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY" and r["version"]==a["version"]
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "staged request identity")
    verify_staged_tag_provenance(a,r)
    check_receipt(a,r,(source/"final-delivery-candidate.json").read_bytes())
    ensure_public_source(a,r,source)
    print("EXACT_RELEASE_ARTIFACT_ADMISSION_PASS",r["engineering_tree"],flush=True)


def prepare(a,out,root,*,publish_source=False,stage_only=False):
    r=read_request(a,root)
    check_tree(a,r)
    collect_inputs(a,r,out,root)
    from release_delivery import stage_delivery
    successful_run(a["delivery"]["run_id"])
    with archive(a["delivery"],root,"final-delivery") as z:
        stage_delivery(a,r,z,out)
    if stage_only:
        return write_admitted_metadata(a,r,out)
    complete_admission(a,r,out,publish_source=publish_source)


def verify_publisher_repair(version,head,event):
    """Reuse the original successful promotion only for publisher-only repair."""
    pr=event["pull_request"]
    require(pr["head"]["ref"]=="dev" and pr["base"]["ref"]=="main" and
            pr["head"]["repo"]["full_name"]==pr["base"]["repo"]["full_name"]==REPO and
            pr["head"]["sha"]==head,"publisher repair must be same-repository dev-to-main")
    base=pr["base"]["sha"]
    require(re.fullmatch(r"[a-f0-9]{40}",base) is not None,"publisher repair base")
    require(tomllib.loads(run("git","show",base+":rust/Cargo.toml").decode())["workspace"]["package"]["version"]==version,
            "publisher repair cannot change version")
    pins=re.findall(r"^QuPRS-Reviewed-Run: ([1-9][0-9]*)$",pr.get("body") or "",re.M)
    require(len(pins)==1,"explicit prior producer run required for publisher repair")
    found=discover_candidate(version,base,int(pins[0]))
    changes=set(run("git","diff","--name-only","--no-renames",found["revision"],head).decode().splitlines())
    require(changes and changes<=PUBLISHER_PATHS,"publisher repair modifies engineering source: "+str(changes-PUBLISHER_PATHS))
    print("Publisher-only repair: reuse verified Release-Ready",found["producer_run"],
          "engineering tree",found["engineering_tree"],flush=True)


def main():
    if sys.argv[1:]==["--verify-publisher-repair"]:
        from release_version import verify_source
        require(os.environ.get("GITHUB_EVENT_NAME")=="pull_request","publisher repair PR required")
        version,_=verify_source()
        head=run("git","rev-parse","HEAD").decode().strip()
        verify_publisher_repair(version,head,json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()))
        return
    if len(sys.argv)==4 and sys.argv[1]=="--publish-github-release":
        publish_github_release(Path(sys.argv[2]).resolve(),Path(sys.argv[3]).resolve())
        return
    if len(sys.argv)==4 and sys.argv[1]=="--publish-staged-source":
        publish_staged_source(Path(sys.argv[2]).resolve(),sys.argv[3])
        return
    if len(sys.argv)==3 and sys.argv[1]=="--stage-tag":
        from release_version import verify_source
        version,_=verify_source()
        head=run("git","rev-parse","HEAD").decode().strip()
        previous=approval(REQUEST_PATH)
        out=Path(sys.argv[2]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            digest=stage_tag_candidate(previous,version,head,out,Path(tmp))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
            output.write("approval_sha256="+digest+"\n")
        return
    if sys.argv[1:]==["--discover"] or (len(sys.argv)==3 and sys.argv[1]=="--replay-candidate"):
        from release_version import verify_source
        version,_=verify_source()
        head=run("git","rev-parse","HEAD").decode().strip()
        found=discover_candidate(version,head)
        if sys.argv[1]=="--discover":
            print(json.dumps(found,sort_keys=True,indent=2))
        else:
            with tempfile.TemporaryDirectory() as tmp:
                replay_candidate(found,Path(sys.argv[2]).resolve(),Path(tmp))
        return
    publish_source=len(sys.argv)==3 and sys.argv[1]=="--publish-source"
    require(len(sys.argv)==2 or publish_source,"usage: prepare_admitted_release.py [--publish-source] OUTPUT | --discover | --replay-candidate OUTPUT")
    from release_version import verify_source
    version,_=verify_source()
    a=approval(REQUEST_PATH)
    out=Path(sys.argv[-1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        if version==a["version"]:
            prepare(a,out,Path(tmp),publish_source=publish_source)
        else:
            require(publish_source,"RAWMOCS_NATIVE_DISTRIBUTION_HOLD: signed tag required for automatic admission")
            head=run("git","rev-parse","HEAD").decode().strip()
            approved,r=admit_signed_candidate(a,version,head,out,Path(tmp))
            complete_admission(approved,r,out,publish_source=True)


if __name__=="__main__":
    main()
