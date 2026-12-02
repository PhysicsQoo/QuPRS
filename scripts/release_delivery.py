#!/usr/bin/env python3
"""Replay admitted notice-only release bytes; never build or grant approval."""
import base64
import csv
import email.parser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(z,n):
    require(z.namelist().count(n)==1,"missing or duplicate "+n)
    return z.read(n)
def safe(n):
    p=PurePosixPath(n)
    require(p.parts and not p.is_absolute() and ".." not in p.parts and ".git" not in p.parts and not any(c in n for c in ("\\","\r","\n")),"unsafe member "+n)
    return p
def entries(z):
    names=z.namelist()
    require(len(names)==len(set(names)),"duplicate members")
    for i in z.infolist():
        safe(i.filename)
        require((i.external_attr>>16)&0o170000!=0o120000,"symlink member "+i.filename)
    return {n:read(z,n) for n in names if not n.endswith("/")}
def verify_record(e,record):
    rows=list(csv.reader(io.StringIO(e[record].decode())))
    require(len(rows)==len(e) and {x[0] for x in rows}==set(e),"RECORD inventory")
    for n,h,s in rows:
        expected="sha256="+base64.urlsafe_b64encode(hashlib.sha256(e[n]).digest()).decode().rstrip("=")
        require((not h and not s) if n==record else h==expected and s==str(len(e[n])),"RECORD digest "+n)

def check_receipt(a,r,data):
    pin=a["delivery"];require(sha(data)==pin["sha256"],"reviewed delivery receipt")
    d=json.loads(data)
    require(d["status"]=="FINAL_DELIVERY_CANDIDATE_ONLY" and d["version"]==a["version"] and d["engineering_tree"]==r["engineering_tree"] and d["request_sha256"]==a["request"]["sha256"],"delivery identity")
    require(d["distribution_authorized"] is False and d["publication_authorized"] is False and d["third_party_rebuilds"]==0,"unexpected delivery producer authority")
    v=d["delivery"]
    require(v["source_url"]==a["source_delivery_url"] and v["source_sha256"]==r["source_archive"]["sha256"] and v["guide_url"]==a["source_guide_url"] and v["guide_sha256"]==pin["guide_sha256"],"approved source pointers")
    require(d["sdist"]==r["sdist"] and set(d["wheels"])==set(r["wheels"]) and len(d["wheels"])==4,"distribution inventory")
    require(d["browser"]["sha256"]==pin["browser_sha256"] and d["browser"]["source_revision"]==pin["browser_source_revision"]==r["dev_revision"],"browser pin")
    for n,row in d["wheels"].items():
        require(Path(n).name==n and row["filename"]==n and row["platform"]==r["wheels"][n]["platform"] and row["original_sha256"]==r["wheels"][n]["sha256"],"original wheel binding")
    return d

def verify_notice_binding(original, bound, row, receipt, revision, tree, source_sha):
    """Verify the notice-only intermediate Wheel, before final source URLs."""
    from release_relink_delta import native_members, external_members
    require(sha(original)==row["versioned_wheel"] and sha(bound)==row["staged_wheel_sha256"],
            "notice binding wheel digest")
    require(receipt["tree"]==tree and receipt["revision"]==revision
            and receipt["rust_source_sha256"]==source_sha
            and receipt["distribution_authorized"] is False and receipt["publication_authorized"] is False,
            "notice binding identity")
    with zipfile.ZipFile(io.BytesIO(original)) as a, zipfile.ZipFile(io.BytesIO(bound)) as b:
        x,y=entries(a),entries(b)
        old_modes={i.filename:(i.external_attr,i.create_system) for i in a.infolist()}
        new_modes={i.filename:(i.external_attr,i.create_system) for i in b.infolist()}
    require(all(new_modes.get(n)==v for n,v in old_modes.items()),"notice binding original modes")
    meta,=[n for n in x if n.endswith(".dist-info/METADATA")]
    prefix=meta.removesuffix("METADATA");record=prefix+"RECORD";review=prefix+"quprs-external-source-review.json"
    added=set(y)-set(x)
    require(set(x)<=set(y) and added==set(row["added_members"])
            and all(sha(y[n])==h for n,h in row["added_members"].items()),"notice binding added inventory")
    require(review in added and all(n==review or n.startswith(prefix+"licenses/third-party/external-candidates/")
                or n.startswith(prefix+"licenses/third-party/rust-toolchain/") for n in added),
            "notice binding non-license addition")
    require(all(x[n]==y[n] for n in x if n not in (meta,record)),"notice binding original payload changed")
    header,sep,body=x[meta].partition(b"\n\n")
    expected=header+b"".join(b"\nLicense-File: "+n.removeprefix(prefix+"licenses/").encode()
                            for n in sorted(added-{review}))+sep+body
    require(sep and y[meta]==expected,"notice binding metadata drift")
    verify_record(x,record);verify_record(y,record)
    native=native_members(original);require(native==native_members(bound)==row["native_members"]
            and external_members(native)==row["external_unchanged"] and not row["external_changed"],
            "notice binding native drift")
    er=json.loads(y[review])
    require(er["tree"]==tree and er["revision"]==revision and er["build_revision"]==revision
            and er["original_wheel_sha256"]==sha(original) and er["rust_source_sha256"]==source_sha
            and er["distribution_authorized"] is False and er["external_exact_identity"]==row["external_unchanged"],
            "notice binding review identity")
    require(all(prefix+"licenses/"+n in y and sha(y[prefix+"licenses/"+n])==h for n,h in er["notice_files"].items())
            and set(added-{review})<={prefix+"licenses/"+n for n in er["notice_files"]},
            "notice binding notice hashes")
    return {"original_sha256":sha(original),"bound_sha256":sha(bound),"native_members":native,
            "added_members":row["added_members"]}


def check_wheel(original,modified,row,delivery):
    require(sha(original)==row["original_sha256"] and sha(modified)==row["sha256"],"wheel digest")
    with zipfile.ZipFile(io.BytesIO(original)) as a,zipfile.ZipFile(io.BytesIO(modified)) as b:
        x,y=entries(a),entries(b)
        require(set(x)==set(y),"wheel inventory changed")
        require([(i.filename,i.external_attr,i.create_system) for i in a.infolist()]==[(i.filename,i.external_attr,i.create_system) for i in b.infolist()],"wheel modes changed")
    metadata,=[n for n in x if n.endswith(".dist-info/METADATA")]
    prefix=metadata.removesuffix("METADATA");notice=prefix+"licenses/NOTICE.md";record=prefix+"RECORD"
    require(set(row["changed_files"])=={metadata,notice,record}=={n for n in x if x[n]!=y[n]},"non-metadata wheel change")
    old_meta=email.parser.BytesParser().parsebytes(x[metadata]);new_meta=email.parser.BytesParser().parsebytes(y[metadata])
    h,sep,body=x[metadata].partition(b"\n\n")
    require(sep and y[metadata]==h+b"\nProject-URL: Corresponding Source, "+delivery["source_url"].encode()+b"\nProject-URL: Rebuild and Relink, "+delivery["guide_url"].encode()+sep+body,"exact wheel metadata change")
    require(old_meta.get_all("License-File")==new_meta.get_all("License-File") and old_meta.get("License-Expression")==new_meta.get("License-Expression"),"license declaration change")
    require(y[notice].startswith(x[notice]) and all(v.encode() in y[notice] for v in (delivery["source_url"],delivery["source_sha256"],delivery["guide_url"])),"notice attribution/source pointers")
    require(row["native_members"] and all(n in x and sha(x[n])==h==sha(y[n]) for n,h in row["native_members"].items()),"native member identity")
    verify_record(x,record);verify_record(y,record)

def check_site(data,d):
    b=d["browser"];require(sha(data)==b["sha256"],"Browser ZIP SHA")
    with zipfile.ZipFile(io.BytesIO(data)) as z:e=entries(z)
    require({n:sha(v) for n,v in e.items()}==b["file_hashes"] and len(e)==b["file_count"],"Browser file hashes")
    wasm={n:sha(v) for n,v in e.items() if n.endswith(".wasm")}
    require(len(wasm)==4 and wasm==b["wasm"],"four WASM identities")
    marker,=[n for n in e if PurePosixPath(n).name=="source-sha.txt"]
    prefix=marker.removesuffix("source-sha.txt")
    require(all(n.startswith(prefix) for n in e) and e[marker].decode().strip()==b["source_revision"],"Browser source marker")
    p=json.loads(e[prefix+"build-provenance.json"])
    require(p["source_sha"]==b["source_revision"] and p["core_wasm_sha256"]==wasm[prefix+"pkg/quprs_web_bg.wasm"] and p["gpmc_wasm_sha256"]==wasm[prefix+"engines/gpmc.wasm"] and p["phase_wasm_sha256"]==wasm[prefix+"engines/phase.wasm"],"Browser build provenance")
    raw,=[h for n,h in wasm.items() if n.endswith("/rawmocs.wasm")]
    require(raw==p["rawmocs_wasm_sha256"],"RaWMoCS identity")
    for n in ("NOTICE.md","SOURCE_DELIVERY.md","engines/sources/quprs-core/REBUILD.md","THIRD_PARTY_NOTICES.md"):
        require(d["delivery"]["source_url"].encode() in e[prefix+n],"Browser missing source pointer "+n)
    require(d["delivery"]["guide_url"].encode() in e[prefix+"NOTICE.md"],"Browser guide pointer")
    return {n.removeprefix(prefix):v for n,v in e.items()}

def stage_delivery(a,r,z,out,*,review_only=False):
    raw=read(z,"final-delivery-candidate.json");d=check_receipt(a,r,raw)
    source=out/"source";dist=out/"python"
    guide_name=f"quprs-v{a['version']}-source-delivery.zip"
    guide=read(z,guide_name);require(sha(guide)==d["delivery"]["guide_sha256"],"source guide digest")
    with zipfile.ZipFile(io.BytesIO(guide)) as g:
        e=entries(g);w=json.loads(e["external-modified-mpfr-witness.json"])
        require(sha(e["external-modified-mpfr-witness.json"])==d["delivery"]["external_relink_witness_sha256"],"external witness digest")
        delta_present=("external-relink-delta.json" in e or "external_relink_delta_sha256" in d["delivery"]
                       or "external_relink_delta_sha256" in a["delivery"])
        if delta_present:
            from release_relink_delta import verify_delta
            verify_delta(a,r,d,e,source/r["source_archive"]["name"],dist,review_only=review_only)
        else:
            require(sha(e["external-modified-mpfr-witness.json"])==d["delivery"]["external_relink_witness_sha256"] and w["status"]=="EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS" and w["tree"]==r["engineering_tree"] and w["source_sha256"]==r["source_archive"]["sha256"] and set(w["solver_observations"])=={"ganak","gpmc"} and all(x["marker"] and x["original_count"]==x["modified_count"] for x in w["solver_observations"].values()) and w["rebuilt_executables_distributed"] is False,"external relink evidence")
        require(d["delivery"]["source_url"].encode() in e["RELINK.md"],"guide source URL")
    site_name=f"quprs-v{a['version']}-browser-delivery-candidate.zip"
    require(d["browser"]["name"]==site_name,"browser filename")
    site=read(z,site_name);check_site(site,d)
    # All verification precedes writes. Do not transform a native file.
    replacements={}
    for n,row in d["wheels"].items():
        data=read(z,"wheels/"+row["platform"]+"/"+n)
        check_wheel((dist/n).read_bytes(),data,row,d["delivery"])
        replacements[n]=data
    for n,data in replacements.items():(dist/n).write_bytes(data)
    (source/guide_name).write_bytes(guide)
    (source/site_name).write_bytes(site)
    (source/"final-delivery-candidate.json").write_bytes(raw)
    print("FINAL_DELIVERY_REPLAY_PASS",len(replacements),"browser_files",d["browser"]["file_count"],flush=True)
    return d

def stage_released_browser(release_dir,out):
    from prepare_admitted_release import approval,REQUEST_PATH,check_source_scope,source_delivery
    a=approval(REQUEST_PATH)
    data=(release_dir/"release-request.json").read_bytes()
    require(sha(data)==a["request"]["sha256"],"published request digest")
    r=json.loads(data)
    head=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    check_source_scope(a,r,head)
    d=check_receipt(a,r,(release_dir/"final-delivery-candidate.json").read_bytes())
    rev=d["browser"]["source_revision"]
    require(subprocess.check_output(["git","rev-parse",rev+"^{tree}"],text=True).strip()==r["engineering_tree"],"Browser engineering tree")
    subprocess.run(["git","merge-base","--is-ancestor",rev,head],check=True)
    e=check_site((release_dir/d["browser"]["name"]).read_bytes(),d)
    source_delivery(a["source_delivery_url"],r["source_archive"]["sha256"])
    source_delivery(a["source_guide_url"],a["delivery"]["guide_sha256"])
    require(not out.exists(),"site staging path exists");out.mkdir(parents=True)
    for n,b in e.items():
        p=out/safe(n);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
    print("SIGNED_RELEASE_BROWSER_ARTIFACT_REPLAY_PASS",len(e),flush=True)

if __name__=="__main__":
    require(len(sys.argv)==3,"usage: release_delivery.py RELEASE_DIR OUTPUT_SITE")
    stage_released_browser(*(Path(x).resolve() for x in sys.argv[1:]))
