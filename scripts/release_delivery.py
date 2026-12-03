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

def seal_delivery_wheel(original,name,row,delivery,notice_add):
    """Generate reviewed-delivery candidate bytes from an already bound wheel.

    No compilation, publication, or distribution authority is conferred.
    """
    from release_relink_delta import native_members
    require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
    require(sha(original)==row["sha256"],"bound wheel digest")
    for field in ("source_url","guide_url"):
        url=delivery[field]
        require(url.startswith("https://") and not any(c in url for c in "\r\n"),"invalid delivery URL")
    require(re.fullmatch(r"[a-f0-9]{64}",delivery["source_sha256"]) is not None,"source digest")
    require(all(delivery[k].encode() in notice_add for k in ("source_url","source_sha256","guide_url")),"notice source pointers")
    with zipfile.ZipFile(io.BytesIO(original)) as src:
        e=entries(src)
        metadata,=[n for n in e if n.endswith(".dist-info/METADATA")]
        prefix=metadata.removesuffix("METADATA")
        notice=prefix+"licenses/NOTICE.md"
        record=prefix+"RECORD"
        require(not any(n in e for n in (record+".jws",record+".p7s")),"signed wheel")
        verify_record(e,record)
        header,sep,body=e[metadata].partition(b"\n\n")
        require(sep and b"Project-URL: Corresponding Source," not in header
                and b"Project-URL: Rebuild and Relink," not in header
                and b"## Corresponding source and relinking" not in e[notice],"duplicate delivery pointers")
        e[metadata]=header+b"\nProject-URL: Corresponding Source, "+delivery["source_url"].encode()+b"\nProject-URL: Rebuild and Relink, "+delivery["guide_url"].encode()+sep+body
        e[notice]+=notice_add
        lines=io.StringIO(newline="")
        writer=csv.writer(lines,lineterminator="\n")
        for n,data in sorted(e.items()):
            digest="sha256="+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            writer.writerow((n,"","") if n==record else (n,digest,len(data)))
        e[record]=lines.getvalue().encode()
        verify_record(e,record)
        meta=email.parser.BytesParser().parsebytes(e[metadata])
        licenses=meta.get_all("License-File",[])
        require(licenses and len(licenses)==len(set(licenses))
                and all(prefix+"licenses/"+n in e for n in licenses),"license declaration payload")
        output=io.BytesIO()
        with zipfile.ZipFile(output,"w") as dst:
            for info in src.infolist():
                dst.writestr(info,b"" if info.is_dir() else e[info.filename],compresslevel=1)
    modified=output.getvalue()
    result={"filename":name,"platform":row["platform"],"original_sha256":sha(original),
            "sha256":sha(modified),"changed_files":sorted((metadata,notice,record)),
            "unchanged_files":len(e)-3,"native_members":native_members(original),
            "license_file_count":len(licenses),"metadata":metadata,"notice":notice}
    check_wheel(original,modified,result,delivery)
    return modified,result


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


def browser_build_inputs(core_zip,tested,lock,revision):
    """Read the exact existing core artifact; never infer its compiler from a runner."""
    with zipfile.ZipFile(core_zip) as z:
        require(read(z,"build-evidence/Cargo.lock")==lock,"actual Browser lock")
        require(read(z,"web/pkg/quprs_web_bg.wasm")==tested["pkg/quprs_web_bg.wasm"],
                "tested Browser core mismatch")
        raw=read(z,"build-evidence/rustc-vV.txt")
        fields=raw.decode().splitlines()
        values=[]
        for key,pattern in (("release",r"\d+\.\d+\.\d+"),("commit-hash",r"[0-9a-f]{40}")):
            matches=[line.removeprefix(key+": ") for line in fields if line.startswith(key+": ")]
            require(len(matches)==1 and re.fullmatch(pattern,matches[0]),"Browser compiler "+key)
            values.append(matches[0])
        docs={n:read(z,"build-evidence/"+n) for n in ("COPYRIGHT.html","COPYRIGHT-library.html")}
    require(all(docs.values()),"empty compiler copyright")
    require(tested["source-sha.txt"].decode().strip()==revision and
            json.loads(tested["build-provenance.json"])["source_sha"]==revision,
            "Browser source identity")
    return raw,values[0],values[1],docs


def prepare_browser_recipient(history,oldsite,source,tested_site,core_zip,project,out):
    """Produce the actual offline replay receipt and prepared site, without a build.

    Signed historical recipient recipes and notices are reused only where the
    locked inputs remain identical. Source and runtime drift fail closed.
    """
    import tarfile
    import tempfile
    import tomllib
    from release_version import verify_source
    from release_relink_delta import (RECIPE, source_inventory, retarget_recipe, encode, file_sha)
    from seal_native_wheel_notices import write_member

    def git(*args):
        return subprocess.check_output(["git",*args],cwd=project,timeout=120)

    version,_=verify_source(project)
    revision=git("rev-parse","HEAD").decode().strip()
    tree=git("rev-parse","HEAD^{tree}").decode().strip()
    srcsha=file_sha(source)
    require(source.name=="quprs-v"+version+"-source-only-candidate.tar.gz","current source filename")
    manifest,_=source_inventory(source,srcsha,tree)
    require(manifest["revision"]==revision,"current source revision")
    oldr=json.loads(history["request_raw"])
    oldd=json.loads(history["delivery_raw"])
    oldsource=oldr["source_archive"]["sha256"]
    oldmanifest,_=source_inventory(history["source"],oldsource,oldr["engineering_tree"])
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        previous=entries(z)
    recipe=retarget_recipe(previous[RECIPE],oldr,
              {"source_archive":{"sha256":srcsha},"engineering_tree":tree},
              len(oldmanifest["sources"]),len(manifest["sources"]))
    with zipfile.ZipFile(tested_site) as z:
        original=entries(z)
    lock=git("show","HEAD:rust/Cargo.lock")
    require((project/"rust/Cargo.lock").read_bytes()==lock,"engineering lock mutation")
    rustc,compiler,commit,docs=browser_build_inputs(core_zip,original,lock,revision)
    wasm={n:sha(b) for n,b in original.items() if n.endswith(".wasm")}
    require(len(wasm)==4,"four tested WASM")
    for n,h in wasm.items():
        if n=="engines/gpmc.wasm" or n.endswith("/rawmocs.wasm"):
            require(oldd["browser"]["wasm"][n]==h,"external Browser WASM drift")
    gpmc="engines/sources/gpmc-mpfr-browser-source.tar.gz"
    def tar_hashes(data):
        with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
            result={}
            for m in t:
                safe(m.name)
                if m.isdir():continue
                require(m.isfile() and m.name not in result,"unexpected Browser source member")
                result[m.name]=hashlib.file_digest(t.extractfile(m),"sha256").hexdigest()
            return result
    require(tar_hashes(original[gpmc])==tar_hashes(oldsite[gpmc]),"GPMC Browser source drift")
    core="engines/sources/quprs-core/"
    historical=json.loads(oldsite["core-target-notice-review.json"])
    historical_notices=historical.get("notice_payload",historical.get("payload"))
    require(isinstance(historical_notices,dict) and historical_notices,"historical notice inventory")
    require(not out.exists(),"Browser recipient output exists")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".browser-recipient-",dir=out.parent) as tmp:
        work=Path(tmp);stage=work/"candidate";stage.mkdir()
        offline=stage/"offline";offline.mkdir()
        native=work/"native.tar.gz"
        with tarfile.open(source,"r:gz") as t:
            import shutil
            with native.open("wb") as dst:
                shutil.copyfileobj(t.extractfile("rust/quprs-native-rust-source-candidate.tar.gz"),dst)
        native_sha=file_sha(native)
        require(native_sha==manifest["rust_source_sha256"],"native source digest")
        # The original signed recipe is changed only at the three validated pins.
        (offline/RECIPE).write_bytes(recipe)
        subprocess.run([sys.executable,str(offline/RECIPE),str(source),
                        str(work/"external-reconstructed")],check=True,timeout=180)
        vendor_recipe=oldsite[core+"prepare_browser_core_vendor.py"]
        supplement=oldsite[core+"browser-lock-source-supplement.zip"]
        require(re.search(rb'^SUPPLEMENT="'+sha(supplement).encode()+rb'"history, request_raw, dist, source, relink, offline, tested_site, prepared_site, out):
    """Package a review-only delivery from staged, verified engineering inputs.

    Browser recipient preparation and offline replay must have already run.
    Do not infer their success, or grant publication authority, here.
    """
    import tempfile
    from release_relink_delta import (PROOF, RECIPE, ROUTE_FILES, WITNESS, PLATFORMS,
                                      derive_delta, encode, file_sha, source_inventory)
    from seal_native_wheel_notices import write_member
    r=json.loads(request_raw)
    version=r["version"];tree=r["engineering_tree"];dev=r["dev_revision"]
    require(re.fullmatch(r"\d+\.\d+\.\d+",version) and r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY"
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "review-only release request")
    require(len(r["wheels"])==4 and {v["platform"] for v in r["wheels"].values()}==PLATFORMS,
            "four-platform wheel inventory")
    source_name="quprs-v"+version+"-source-only-candidate.tar.gz"
    require(source.name==source_name==r["source_archive"]["name"],"source archive name")
    srcsha=file_sha(source)
    require(srcsha==r["source_archive"]["sha256"],"source archive digest")
    manifest,_=source_inventory(source,srcsha,tree)
    require(manifest["revision"]==r["revision"],"current source revision")
    guide_name="quprs-v"+version+"-source-delivery.zip"
    site_name="quprs-v"+version+"-browser-delivery-candidate.zip"
    url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+version+"/"
    delivery={"source_url":url+source_name,"source_sha256":srcsha,"guide_url":url+guide_name,
              "public_source_verified":False}
    offraw=(offline/"offline-source-browser-replay.json").read_bytes()
    off=json.loads(offraw)
    require(sha(offraw)==r["offline_source_browser_receipt_sha256"]
            and off["status"]=="V"+version.replace(".","")+"_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS"
            and off["engineering_tree"]==tree and off["source_revision"]==dev
            and off["source_archive_sha256"]==srcsha and off["native_source_sha256"]==manifest["rust_source_sha256"]
            and off["distribution_authorized"] is False and off["publication_authorized"] is False,
            "current offline source and Browser replay")
    rr=relink.read_bytes();w=json.loads(rr)
    require(w["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and w["tree"]==tree
            and w["source_sha256"]==manifest["rust_source_sha256"]
            and w["distribution_authorized"] is False and w["modified_wheel_distributed"] is False,
            "current native relink receipt")
    require(manifest["sources"]["provenance/v"+version.replace(".","")+"-relink-witness.json"]==sha(rr),
            "source-bound relink receipt")
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        previous=entries(z)
    guide={n:previous[n] for n in ROUTE_FILES}
    guide[RECIPE]=(offline/RECIPE).read_bytes()
    proof=derive_delta(history,r,guide,source,dist)
    rawproof=encode(proof)
    guide[PROOF]=rawproof
    guide["relink-witness.json"]=rr
    guide["offline-source-browser-replay.json"]=offraw
    delivery["external_relink_witness_sha256"]=proof["historical_witness_sha256"]
    delivery["external_relink_delta_sha256"]=sha(rawproof)
    notice=("\n\n## Corresponding source and relinking\n\n"
            "Corresponding source: "+delivery["source_url"]+"\n\nSHA256: "+srcsha+
            "\n\nRebuild and relink guide: "+delivery["guide_url"]+
            "\n\nThe original external modified-library witness belongs to "+proof.get("witness_origin_tag",history["tag"])+
            ". The current delta checks unchanged external binary and source identities; "
            "it is not a new external runtime relink test. Current representative native relink "
            "and offline source reconstruction evidence are recorded separately in the guide.\n").encode()
    guide["RELINK.md"]=b"# QuPRS source delivery and relinking\n"+notice+(
        "\nDownload and verify the source archive above, then extract this guide. "
        "To reconstruct the exact external source inputs offline, run:\n\n"
        "```sh\npython3 "+RECIPE+" "+source_name+" external-reconstructed\n```\n\n"
        "The output directory must not exist. Consult the preserved external-relink-route.json "
        "and source-relink-index.json for the historical relink scope; this reconstruction "
        "command does not itself rebuild or run the modified library.\n").encode()
    guide["SOURCE_DELIVERY.md"]=guide["RELINK.md"]

    # Preserve all tested runtime bytes. Supplemental recipient material is
    # supplied by the offline Browser preparation, not invented by packaging.
    tested_bytes=tested_site.read_bytes();prepared_bytes=prepared_site.read_bytes()
    require(sha(tested_bytes)==r["tested_browser_zip_sha256"] and sha(prepared_bytes)==r["prepared_browser_zip_sha256"],
            "staged Browser artifact digest")
    with zipfile.ZipFile(io.BytesIO(tested_bytes)) as z:original=entries(z)
    with zipfile.ZipFile(io.BytesIO(prepared_bytes)) as z:site=entries(z)
    require(set(original)<=set(site),"tested Browser files missing")
    changed={n for n,b in original.items() if site[n]!=b}
    require(changed=={"NOTICE.md"} and site["NOTICE.md"].startswith(original["NOTICE.md"]),
            "tested Browser payload changed")
    wasm={n:sha(b) for n,b in original.items() if n.endswith(".wasm")}
    require(len(wasm)==4 and {n:sha(b) for n,b in site.items() if n.endswith(".wasm")}==wasm
            and wasm["pkg/quprs_web_bg.wasm"]==off["core_wasm_sha256"],"tested WASM identity")
    require(off["notice_payload"] and all(sha(site[n])==h for n,h in off["notice_payload"].items()),
            "Browser recipient notice payload")
    require(site["core-target-notice-review.json"]==offraw
            and sha(site["engines/sources/quprs-core/quprs-core-workspace.tar.gz"])==off["workspace_sha256"]
            and site["engines/sources/quprs-core/prepare_browser_core_vendor.py"]==(offline/"prepare_browser_core_vendor.py").read_bytes(),
            "Browser recipient source preparation")
    require(PROOF not in original and site.get(PROOF,rawproof)==rawproof,"Browser external relink proof")
    site[PROOF]=rawproof
    # Both Browser and wheel point to the same source and guide. Only the
    # proof generated here is added to the previously prepared recipient site.
    site_zip=io.BytesIO()
    with zipfile.ZipFile(site_zip,"w") as z:
        for n,b in sorted(site.items()):write_member(z,n,b)
    site_bytes=site_zip.getvalue()
    browser={"name":site_name,"sha256":sha(site_bytes),"source_revision":dev,
             "file_count":len(site),"changed_files":sorted(changed),"added_files":sorted(set(site)-set(original)),
             "unchanged_files":len(original)-len(changed),"file_hashes":{n:sha(b) for n,b in site.items()},"wasm":wasm}
    check_site(site_bytes,{"browser":browser,"delivery":delivery})
    require(not out.exists(),"delivery candidate output already exists")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".final-delivery-",dir=out.parent) as tmp:
        stage=Path(tmp)/"delivery";stage.mkdir()
        with zipfile.ZipFile(stage/guide_name,"w") as z:
            for n,b in sorted(guide.items()):write_member(z,n,b)
        delivery["guide_sha256"]=file_sha(stage/guide_name)
        rows={}
        for name,row in sorted(r["wheels"].items()):
            require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
            modified,result=seal_delivery_wheel((dist/name).read_bytes(),name,row,delivery,notice)
            dest=stage/"wheels"/row["platform"]/name
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(modified)
            rows[name]=result
        (stage/site_name).write_bytes(site_bytes)
        d={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":version,"engineering_tree":tree,
           "request_sha256":sha(request_raw),"delivery":delivery,"wheels":rows,"sdist":r["sdist"],"browser":browser,
           "scope":"metadata-only delivery; current recipient evidence and historical external relink delta",
           "third_party_rebuilds":0,"distribution_authorized":False,"publication_authorized":False}
        raw=encode(d)
        pins={"version":version,"request":{"sha256":sha(request_raw)},"source_delivery_url":delivery["source_url"],
              "source_guide_url":delivery["guide_url"],"delivery":{"sha256":sha(raw),
              "guide_sha256":delivery["guide_sha256"],"browser_sha256":browser["sha256"],"browser_source_revision":dev}}
        require(check_receipt(pins,r,raw)==d,"delivery receipt replay")
        (stage/"final-delivery-candidate.json").write_bytes(raw)
        (stage/PROOF).write_bytes(rawproof)
        (stage/"SHA256SUMS").write_text("".join(file_sha(p)+"  "+p.relative_to(stage).as_posix()+"\n"
            for p in sorted(stage.rglob("*")) if p.is_file()))
        stage.rename(out)
    print("FINAL_DELIVERY_CANDIDATE_ONLY",sha(raw),"wheels",len(rows),flush=True)
    return d


def stage_delivery(a,r,z,out):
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
            verify_delta(a,r,d,e,source/r["source_archive"]["name"],dist)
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

def main():
    # Keep the existing stable Pages invocation unchanged.
    if len(sys.argv)==3 and sys.argv[1] not in {'assemble','prepare-browser'}:
        stage_released_browser(*(Path(x).resolve() for x in sys.argv[1:]))
        return
    import argparse
    import tempfile
    from prepare_admitted_release import api
    from release_relink_delta import load_history,PLATFORMS
    p=argparse.ArgumentParser(description="Prepare and assemble review-only release delivery")
    modes=p.add_subparsers(dest="mode",required=True)
    for mode,flags in (("assemble",("request","binding","source","relink","offline","tested-site","prepared-site","out")),
                       ("prepare-browser",("source","tested-site","core","project","out"))):
        parser=modes.add_parser(mode)
        parser.add_argument("--anchor-tag",required=True)
        for flag in flags:
            parser.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args()
    require(re.fullmatch(r"v\d+\.\d+\.\d+",a.anchor_tag),"stable witness anchor tag required")
    ref=api("git/ref/tags/"+a.anchor_tag)
    require(ref["object"]["type"]=="tag","signed annotated witness anchor required")
    obj=ref["object"]["sha"];commit=api("git/tags/"+obj)["object"]["sha"]
    with tempfile.TemporaryDirectory(prefix="quprs-delivery-anchor-") as tmp:
        root=Path(tmp)
        history=load_history(a.anchor_tag,commit,obj,root)
        if a.mode=="prepare-browser":
            from release_relink_delta import public_asset
            d=json.loads(history["delivery_raw"])
            prior=public_asset(api("releases/tags/"+a.anchor_tag),a.anchor_tag,
                               d["browser"]["name"],d["browser"]["sha256"],root)
            oldsite=check_site(prior.read_bytes(),d)
            prepare_browser_recipient(history,oldsite,a.source.resolve(),a.tested_site.resolve(),
                                      a.core.resolve(),a.project.resolve(),a.out.resolve())
            return
        raw=a.request.read_bytes();r=json.loads(raw)
        require(len(r["wheels"])==4 and {x["platform"] for x in r["wheels"].values()}==PLATFORMS,"wheel inventory")
        dist=root/"bound";dist.mkdir()
        # The producer retains the existing platform/name layout; use
        # read-only local references, without another wheel archive or copy.
        for n,row in r["wheels"].items():
            require(Path(n).name==n and n.endswith(".whl"),"wheel filename")
            candidate=(a.binding/row["platform"]/n).resolve(strict=True)
            (dist/n).symlink_to(candidate)
        assemble_delivery(history,raw,dist,a.source,a.relink,a.offline,
                          a.tested_site,a.prepared_site,a.out.resolve())


if __name__=="__main__":
    main()
,vendor_recipe,re.M),
                "signed Browser supplement identity")
        for key,value in ((b"NATIVE",native_sha),(b"LOCK",sha(lock))):
            vendor_recipe,count=re.subn(rb'^'+key+rb'="[a-f0-9]{64}"history, request_raw, dist, source, relink, offline, tested_site, prepared_site, out):
    """Package a review-only delivery from staged, verified engineering inputs.

    Browser recipient preparation and offline replay must have already run.
    Do not infer their success, or grant publication authority, here.
    """
    import tempfile
    from release_relink_delta import (PROOF, RECIPE, ROUTE_FILES, WITNESS, PLATFORMS,
                                      derive_delta, encode, file_sha, source_inventory)
    from seal_native_wheel_notices import write_member
    r=json.loads(request_raw)
    version=r["version"];tree=r["engineering_tree"];dev=r["dev_revision"]
    require(re.fullmatch(r"\d+\.\d+\.\d+",version) and r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY"
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "review-only release request")
    require(len(r["wheels"])==4 and {v["platform"] for v in r["wheels"].values()}==PLATFORMS,
            "four-platform wheel inventory")
    source_name="quprs-v"+version+"-source-only-candidate.tar.gz"
    require(source.name==source_name==r["source_archive"]["name"],"source archive name")
    srcsha=file_sha(source)
    require(srcsha==r["source_archive"]["sha256"],"source archive digest")
    manifest,_=source_inventory(source,srcsha,tree)
    require(manifest["revision"]==r["revision"],"current source revision")
    guide_name="quprs-v"+version+"-source-delivery.zip"
    site_name="quprs-v"+version+"-browser-delivery-candidate.zip"
    url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+version+"/"
    delivery={"source_url":url+source_name,"source_sha256":srcsha,"guide_url":url+guide_name,
              "public_source_verified":False}
    offraw=(offline/"offline-source-browser-replay.json").read_bytes()
    off=json.loads(offraw)
    require(sha(offraw)==r["offline_source_browser_receipt_sha256"]
            and off["status"]=="V"+version.replace(".","")+"_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS"
            and off["engineering_tree"]==tree and off["source_revision"]==dev
            and off["source_archive_sha256"]==srcsha and off["native_source_sha256"]==manifest["rust_source_sha256"]
            and off["distribution_authorized"] is False and off["publication_authorized"] is False,
            "current offline source and Browser replay")
    rr=relink.read_bytes();w=json.loads(rr)
    require(w["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and w["tree"]==tree
            and w["source_sha256"]==manifest["rust_source_sha256"]
            and w["distribution_authorized"] is False and w["modified_wheel_distributed"] is False,
            "current native relink receipt")
    require(manifest["sources"]["provenance/v"+version.replace(".","")+"-relink-witness.json"]==sha(rr),
            "source-bound relink receipt")
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        previous=entries(z)
    guide={n:previous[n] for n in ROUTE_FILES}
    guide[RECIPE]=(offline/RECIPE).read_bytes()
    proof=derive_delta(history,r,guide,source,dist)
    rawproof=encode(proof)
    guide[PROOF]=rawproof
    guide["relink-witness.json"]=rr
    guide["offline-source-browser-replay.json"]=offraw
    delivery["external_relink_witness_sha256"]=proof["historical_witness_sha256"]
    delivery["external_relink_delta_sha256"]=sha(rawproof)
    notice=("\n\n## Corresponding source and relinking\n\n"
            "Corresponding source: "+delivery["source_url"]+"\n\nSHA256: "+srcsha+
            "\n\nRebuild and relink guide: "+delivery["guide_url"]+
            "\n\nThe original external modified-library witness belongs to "+proof.get("witness_origin_tag",history["tag"])+
            ". The current delta checks unchanged external binary and source identities; "
            "it is not a new external runtime relink test. Current representative native relink "
            "and offline source reconstruction evidence are recorded separately in the guide.\n").encode()
    guide["RELINK.md"]=b"# QuPRS source delivery and relinking\n"+notice+(
        "\nDownload and verify the source archive above, then extract this guide. "
        "To reconstruct the exact external source inputs offline, run:\n\n"
        "```sh\npython3 "+RECIPE+" "+source_name+" external-reconstructed\n```\n\n"
        "The output directory must not exist. Consult the preserved external-relink-route.json "
        "and source-relink-index.json for the historical relink scope; this reconstruction "
        "command does not itself rebuild or run the modified library.\n").encode()
    guide["SOURCE_DELIVERY.md"]=guide["RELINK.md"]

    # Preserve all tested runtime bytes. Supplemental recipient material is
    # supplied by the offline Browser preparation, not invented by packaging.
    tested_bytes=tested_site.read_bytes();prepared_bytes=prepared_site.read_bytes()
    require(sha(tested_bytes)==r["tested_browser_zip_sha256"] and sha(prepared_bytes)==r["prepared_browser_zip_sha256"],
            "staged Browser artifact digest")
    with zipfile.ZipFile(io.BytesIO(tested_bytes)) as z:original=entries(z)
    with zipfile.ZipFile(io.BytesIO(prepared_bytes)) as z:site=entries(z)
    require(set(original)<=set(site),"tested Browser files missing")
    changed={n for n,b in original.items() if site[n]!=b}
    require(changed=={"NOTICE.md"} and site["NOTICE.md"].startswith(original["NOTICE.md"]),
            "tested Browser payload changed")
    wasm={n:sha(b) for n,b in original.items() if n.endswith(".wasm")}
    require(len(wasm)==4 and {n:sha(b) for n,b in site.items() if n.endswith(".wasm")}==wasm
            and wasm["pkg/quprs_web_bg.wasm"]==off["core_wasm_sha256"],"tested WASM identity")
    require(off["notice_payload"] and all(sha(site[n])==h for n,h in off["notice_payload"].items()),
            "Browser recipient notice payload")
    require(site["core-target-notice-review.json"]==offraw
            and sha(site["engines/sources/quprs-core/quprs-core-workspace.tar.gz"])==off["workspace_sha256"]
            and site["engines/sources/quprs-core/prepare_browser_core_vendor.py"]==(offline/"prepare_browser_core_vendor.py").read_bytes(),
            "Browser recipient source preparation")
    require(PROOF not in original and site.get(PROOF,rawproof)==rawproof,"Browser external relink proof")
    site[PROOF]=rawproof
    # Both Browser and wheel point to the same source and guide. Only the
    # proof generated here is added to the previously prepared recipient site.
    site_zip=io.BytesIO()
    with zipfile.ZipFile(site_zip,"w") as z:
        for n,b in sorted(site.items()):write_member(z,n,b)
    site_bytes=site_zip.getvalue()
    browser={"name":site_name,"sha256":sha(site_bytes),"source_revision":dev,
             "file_count":len(site),"changed_files":sorted(changed),"added_files":sorted(set(site)-set(original)),
             "unchanged_files":len(original)-len(changed),"file_hashes":{n:sha(b) for n,b in site.items()},"wasm":wasm}
    check_site(site_bytes,{"browser":browser,"delivery":delivery})
    require(not out.exists(),"delivery candidate output already exists")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".final-delivery-",dir=out.parent) as tmp:
        stage=Path(tmp)/"delivery";stage.mkdir()
        with zipfile.ZipFile(stage/guide_name,"w") as z:
            for n,b in sorted(guide.items()):write_member(z,n,b)
        delivery["guide_sha256"]=file_sha(stage/guide_name)
        rows={}
        for name,row in sorted(r["wheels"].items()):
            require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
            modified,result=seal_delivery_wheel((dist/name).read_bytes(),name,row,delivery,notice)
            dest=stage/"wheels"/row["platform"]/name
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(modified)
            rows[name]=result
        (stage/site_name).write_bytes(site_bytes)
        d={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":version,"engineering_tree":tree,
           "request_sha256":sha(request_raw),"delivery":delivery,"wheels":rows,"sdist":r["sdist"],"browser":browser,
           "scope":"metadata-only delivery; current recipient evidence and historical external relink delta",
           "third_party_rebuilds":0,"distribution_authorized":False,"publication_authorized":False}
        raw=encode(d)
        pins={"version":version,"request":{"sha256":sha(request_raw)},"source_delivery_url":delivery["source_url"],
              "source_guide_url":delivery["guide_url"],"delivery":{"sha256":sha(raw),
              "guide_sha256":delivery["guide_sha256"],"browser_sha256":browser["sha256"],"browser_source_revision":dev}}
        require(check_receipt(pins,r,raw)==d,"delivery receipt replay")
        (stage/"final-delivery-candidate.json").write_bytes(raw)
        (stage/PROOF).write_bytes(rawproof)
        (stage/"SHA256SUMS").write_text("".join(file_sha(p)+"  "+p.relative_to(stage).as_posix()+"\n"
            for p in sorted(stage.rglob("*")) if p.is_file()))
        stage.rename(out)
    print("FINAL_DELIVERY_CANDIDATE_ONLY",sha(raw),"wheels",len(rows),flush=True)
    return d


def stage_delivery(a,r,z,out):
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
            verify_delta(a,r,d,e,source/r["source_archive"]["name"],dist)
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

def main():
    # Keep the existing stable Pages invocation unchanged.
    if len(sys.argv)==3 and sys.argv[1]!='assemble':
        stage_released_browser(*(Path(x).resolve() for x in sys.argv[1:]))
        return
    import argparse
    import tempfile
    from prepare_admitted_release import api
    from release_relink_delta import load_history,PLATFORMS
    p=argparse.ArgumentParser(description="Assemble a review-only final delivery from staged artifacts")
    p.add_argument("mode",choices=["assemble"])
    p.add_argument("--anchor-tag",required=True)
    for flag in ("request","binding","source","relink","offline","tested-site","prepared-site","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args()
    require(re.fullmatch(r"v\d+\.\d+\.\d+",a.anchor_tag),"stable witness anchor tag required")
    ref=api("git/ref/tags/"+a.anchor_tag)
    require(ref["object"]["type"]=="tag","signed annotated witness anchor required")
    obj=ref["object"]["sha"];commit=api("git/tags/"+obj)["object"]["sha"]
    raw=a.request.read_bytes();r=json.loads(raw)
    require(len(r["wheels"])==4 and {x["platform"] for x in r["wheels"].values()}==PLATFORMS,"wheel inventory")
    with tempfile.TemporaryDirectory(prefix="quprs-delivery-anchor-") as tmp:
        root=Path(tmp)
        history=load_history(a.anchor_tag,commit,obj,root)
        dist=root/"bound";dist.mkdir()
        # The producer retains the existing platform/name layout; use
        # read-only local references, without another wheel archive or copy.
        for n,row in r["wheels"].items():
            require(Path(n).name==n and n.endswith(".whl"),"wheel filename")
            candidate=(a.binding/row["platform"]/n).resolve(strict=True)
            (dist/n).symlink_to(candidate)
        assemble_delivery(history,raw,dist,a.source,a.relink,a.offline,
                          a.tested_site,a.prepared_site,a.out.resolve())


if __name__=="__main__":
    main()
,
                                     key+b'="'+value.encode()+b'"',vendor_recipe,flags=re.M)
            require(count==1,"unexpected historical Browser recipe pin "+key.decode())
        recipe_path=offline/"prepare_browser_core_vendor.py"
        recipe_path.write_bytes(vendor_recipe)
        supplement_path=work/"supplement.zip";supplement_path.write_bytes(supplement)
        lockpath=work/"Cargo.lock";lockpath.write_bytes(lock)
        subprocess.run([sys.executable,str(recipe_path),str(native),str(supplement_path),
                        str(lockpath),str(work/"vendor-replay")],check=True,timeout=180)
        vendor=work/"vendor-replay/native-source/vendor"
        # Reuse the installed toolchain if available. No compilation is performed.
        command=["rustup","run",compiler,"rustc","-vV"]
        actual=subprocess.run(command,capture_output=True,timeout=60)
        if actual.returncode:
            subprocess.run(["rustup","toolchain","install",compiler,"--profile","minimal"],
                           check=True,timeout=300)
            actual=subprocess.run(command,capture_output=True,check=True,timeout=60)
        require(("commit-hash: "+commit).encode() in actual.stdout.splitlines(),"Browser compiler commit")
        def graph(edges):
            raw=subprocess.check_output(["rustup","run",compiler,"cargo","tree","--locked","--offline",
                "--manifest-path",str(project/"rust/Cargo.toml"),"--target","wasm32-unknown-unknown",
                "-p","quprs-web","--edges",edges,"--prefix","none","--format","{p}",
                "--config",'source.crates-io.replace-with="vendored-sources"',
                "--config",'source.vendored-sources.directory='+json.dumps(str(vendor))],
                cwd=project,text=True,timeout=120)
            require((project/"rust/Cargo.lock").read_bytes()==lock,"lock mutation")
            pairs=set()
            for line in raw.splitlines():
                m=re.match(r"^([A-Za-z0-9_-]+) v([^ ]+)(?: |$)",line)
                require(m is not None,"unexpected Cargo graph line")
                pairs.add(m.groups())
            return pairs,raw
        normal,nt=graph("normal");allgraph,bt=graph("normal,build")
        registry={(p["name"],p["version"]):p["checksum"] for p in tomllib.loads(lock.decode())["package"]
                  if p.get("source","").startswith("registry+")}
        oldnormal=historical["normal_registry_components"]
        oldbuild=historical.get("build_only_registry_components",historical.get("build_only_resolution_candidates"))
        require(normal & set(registry)=={(p["component"],p["version"]) for p in oldnormal}
                and normal<=allgraph and (allgraph-normal)&set(registry)==
                {(p["name"],p["version"]) for p in oldbuild}&set(registry),"Browser target dependency drift")
        payload={}
        for row in oldnormal:
            n,v=row["component"],row["version"]
            require(registry[n,v]==row["registry_checksum"],"Browser registry identity")
            for rel,h in row["notice_candidates"].items():
                p="licenses/quprs-core/registry/"+n+"-"+v+"/"+rel
                data=(vendor/(n+"-"+v)/safe(rel)).read_bytes()
                require(sha(data)==h==sha(oldsite[p])==historical_notices[p],"Browser registry notice "+p)
                payload[p]=data
        for n in historical_notices:
            if n.startswith("licenses/quprs-core/toolchain/"):
                payload[n]=docs[Path(n).name]
        require(set(payload)==set(historical_notices) and
                {Path(n).name for n in payload if n.startswith("licenses/quprs-core/toolchain/")}==set(docs),
                "Browser notice inventory")
        workspace=git("archive","--format=tar.gz","--prefix=quprs-core-source/",revision,
                      "rust","LICENSE.md","NOTICE.md")
        receipt={"status":"V"+version.replace(".","")+"_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS",
                 "engineering_tree":tree,"source_revision":revision,"source_archive_sha256":srcsha,
                 "native_source_sha256":native_sha,"cargo_lock_sha256":sha(lock),
                 "core_wasm_sha256":wasm["pkg/quprs_web_bg.wasm"],"workspace_sha256":sha(workspace),
                 "registry_packages":len(registry),"normal_registry_components":oldnormal,
                 "build_only_registry_components":[{"name":n,"version":v} for n,v in sorted((allgraph-normal)&set(registry))],
                 "notice_payload":{n:sha(b) for n,b in payload.items()},"toolchain":rustc.decode(),
                 "historical_receipt_sha256":sha(oldsite["core-target-notice-review.json"]),
                 "external_reconstruction":{"status":"PASS","recipe_sha256":sha(recipe)},
                 "distribution_authorized":False,"publication_authorized":False,
                 "scope":"offline source and target resolution; no new external relink or release build"}
        offraw=encode(receipt)
        (offline/"offline-source-browser-replay.json").write_bytes(offraw)
        (offline/"cargo-tree-normal.txt").write_text(nt);(offline/"cargo-tree-build.txt").write_text(bt)
        (offline/"quprs-core-workspace.tar.gz").write_bytes(workspace)
        url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+version+"/"
        source_url=url+source.name;guide_url=url+"quprs-v"+version+"-source-delivery.zip"
        olddelivery=oldd["delivery"]
        def current_links(data):
            for before,after in ((olddelivery["source_url"],source_url),(olddelivery["guide_url"],guide_url),
                                 (oldsource,srcsha),(oldr["dev_revision"],revision),
                                 ((historical.get("native_source_sha256") or historical["source_archive_sha256"]),native_sha)):
                data=data.replace(before.encode(),after.encode())
            return data
        scope=("\n\nCurrent source: "+source_url+"\n\nSHA256: "+srcsha+
               "\n\nRebuild and relink: "+guide_url+
               "\n\nRetained third-party runtime and notices are historical evidence; "
               "current offline source and target resolution are recorded separately. Owner review pending.\n").encode()
        oldbase=git("show",oldr["dev_revision"]+":NOTICE.md")
        newbase=git("show",revision+":NOTICE.md")
        require(oldsite["NOTICE.md"].startswith(oldbase) and original["NOTICE.md"]==newbase,
                "Browser notice base identity")
        additions={**payload,core+"browser-lock-source-supplement.zip":supplement,
                   core+"prepare_browser_core_vendor.py":vendor_recipe,core+"quprs-core-workspace.tar.gz":workspace,
                   core+"REBUILD.md":current_links(oldsite[core+"REBUILD.md"])+scope,
                   "core-target-notice-review.json":offraw,"SOURCE_DELIVERY.md":scope,
                   "source-relink-index.json":previous["source-relink-index.json"],
                   "THIRD_PARTY_NOTICES.md":current_links(oldsite["THIRD_PARTY_NOTICES.md"])+scope,
                   "historical-third-party-manifest.json":oldsite["third-party-manifest.json"]}
        em=oldsite["emscripten-runtime-notices.json"]
        for n,h in json.loads(em)["files"].items():
            require(sha(oldsite[n])==h,"historical Emscripten notice "+n)
            additions[n]=oldsite[n]
        additions["emscripten-runtime-notices.json"]=em
        require(not set(additions)&set(original),"Browser supplemental collision")
        site={**original,**additions}
        site["NOTICE.md"]+=current_links(oldsite["NOTICE.md"][len(oldbase):])+scope
        site["third-party-manifest.json"]=encode({"status":"BROWSER_RECIPIENT_CANDIDATE_ONLY",
            "engineering_tree":tree,"source_revision":revision,"source_url":source_url,
            "historical_inventory_sha256":sha(additions["historical-third-party-manifest.json"]),
            "wasm":wasm,"notice_payload":receipt["notice_payload"],"distribution_authorized":False,
            "publication_authorized":False})
        site["DISTRIBUTION_PROVENANCE.json"]=encode({"status":"BROWSER_RECIPIENT_CANDIDATE_ONLY",
            "engineering_tree":tree,"source_revision":revision,"tested_site_zip_sha256":file_sha(tested_site),
            "offline_receipt_sha256":sha(offraw),"publication_authorized":False})
        require({n for n in original if original[n]!=site[n]}=={"NOTICE.md"} and
                {n:sha(b) for n,b in site.items() if n.endswith(".wasm")}==wasm,"Browser runtime mutation")
        prepared=stage/"prepared-browser.zip"
        with zipfile.ZipFile(prepared,"w") as z:
            for n,b in sorted(site.items()):write_member(z,n,b)
        check_site(prepared.read_bytes(),{"delivery":{"source_url":source_url,"guide_url":guide_url},
            "browser":{"sha256":file_sha(prepared),"file_hashes":{n:sha(b) for n,b in site.items()},
                       "file_count":len(site),"wasm":wasm,"source_revision":revision}})
        stage.rename(out)
    print(receipt["status"],"registry",len(registry),"notices",len(payload),flush=True)
    return receipt


def assemble_delivery(history, request_raw, dist, source, relink, offline, tested_site, prepared_site, out):
    """Package a review-only delivery from staged, verified engineering inputs.

    Browser recipient preparation and offline replay must have already run.
    Do not infer their success, or grant publication authority, here.
    """
    import tempfile
    from release_relink_delta import (PROOF, RECIPE, ROUTE_FILES, WITNESS, PLATFORMS,
                                      derive_delta, encode, file_sha, source_inventory)
    from seal_native_wheel_notices import write_member
    r=json.loads(request_raw)
    version=r["version"];tree=r["engineering_tree"];dev=r["dev_revision"]
    require(re.fullmatch(r"\d+\.\d+\.\d+",version) and r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY"
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "review-only release request")
    require(len(r["wheels"])==4 and {v["platform"] for v in r["wheels"].values()}==PLATFORMS,
            "four-platform wheel inventory")
    source_name="quprs-v"+version+"-source-only-candidate.tar.gz"
    require(source.name==source_name==r["source_archive"]["name"],"source archive name")
    srcsha=file_sha(source)
    require(srcsha==r["source_archive"]["sha256"],"source archive digest")
    manifest,_=source_inventory(source,srcsha,tree)
    require(manifest["revision"]==r["revision"],"current source revision")
    guide_name="quprs-v"+version+"-source-delivery.zip"
    site_name="quprs-v"+version+"-browser-delivery-candidate.zip"
    url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+version+"/"
    delivery={"source_url":url+source_name,"source_sha256":srcsha,"guide_url":url+guide_name,
              "public_source_verified":False}
    offraw=(offline/"offline-source-browser-replay.json").read_bytes()
    off=json.loads(offraw)
    require(sha(offraw)==r["offline_source_browser_receipt_sha256"]
            and off["status"]=="V"+version.replace(".","")+"_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS"
            and off["engineering_tree"]==tree and off["source_revision"]==dev
            and off["source_archive_sha256"]==srcsha and off["native_source_sha256"]==manifest["rust_source_sha256"]
            and off["distribution_authorized"] is False and off["publication_authorized"] is False,
            "current offline source and Browser replay")
    rr=relink.read_bytes();w=json.loads(rr)
    require(w["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and w["tree"]==tree
            and w["source_sha256"]==manifest["rust_source_sha256"]
            and w["distribution_authorized"] is False and w["modified_wheel_distributed"] is False,
            "current native relink receipt")
    require(manifest["sources"]["provenance/v"+version.replace(".","")+"-relink-witness.json"]==sha(rr),
            "source-bound relink receipt")
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        previous=entries(z)
    guide={n:previous[n] for n in ROUTE_FILES}
    guide[RECIPE]=(offline/RECIPE).read_bytes()
    proof=derive_delta(history,r,guide,source,dist)
    rawproof=encode(proof)
    guide[PROOF]=rawproof
    guide["relink-witness.json"]=rr
    guide["offline-source-browser-replay.json"]=offraw
    delivery["external_relink_witness_sha256"]=proof["historical_witness_sha256"]
    delivery["external_relink_delta_sha256"]=sha(rawproof)
    notice=("\n\n## Corresponding source and relinking\n\n"
            "Corresponding source: "+delivery["source_url"]+"\n\nSHA256: "+srcsha+
            "\n\nRebuild and relink guide: "+delivery["guide_url"]+
            "\n\nThe original external modified-library witness belongs to "+proof.get("witness_origin_tag",history["tag"])+
            ". The current delta checks unchanged external binary and source identities; "
            "it is not a new external runtime relink test. Current representative native relink "
            "and offline source reconstruction evidence are recorded separately in the guide.\n").encode()
    guide["RELINK.md"]=b"# QuPRS source delivery and relinking\n"+notice+(
        "\nDownload and verify the source archive above, then extract this guide. "
        "To reconstruct the exact external source inputs offline, run:\n\n"
        "```sh\npython3 "+RECIPE+" "+source_name+" external-reconstructed\n```\n\n"
        "The output directory must not exist. Consult the preserved external-relink-route.json "
        "and source-relink-index.json for the historical relink scope; this reconstruction "
        "command does not itself rebuild or run the modified library.\n").encode()
    guide["SOURCE_DELIVERY.md"]=guide["RELINK.md"]

    # Preserve all tested runtime bytes. Supplemental recipient material is
    # supplied by the offline Browser preparation, not invented by packaging.
    tested_bytes=tested_site.read_bytes();prepared_bytes=prepared_site.read_bytes()
    require(sha(tested_bytes)==r["tested_browser_zip_sha256"] and sha(prepared_bytes)==r["prepared_browser_zip_sha256"],
            "staged Browser artifact digest")
    with zipfile.ZipFile(io.BytesIO(tested_bytes)) as z:original=entries(z)
    with zipfile.ZipFile(io.BytesIO(prepared_bytes)) as z:site=entries(z)
    require(set(original)<=set(site),"tested Browser files missing")
    changed={n for n,b in original.items() if site[n]!=b}
    require(changed=={"NOTICE.md"} and site["NOTICE.md"].startswith(original["NOTICE.md"]),
            "tested Browser payload changed")
    wasm={n:sha(b) for n,b in original.items() if n.endswith(".wasm")}
    require(len(wasm)==4 and {n:sha(b) for n,b in site.items() if n.endswith(".wasm")}==wasm
            and wasm["pkg/quprs_web_bg.wasm"]==off["core_wasm_sha256"],"tested WASM identity")
    require(off["notice_payload"] and all(sha(site[n])==h for n,h in off["notice_payload"].items()),
            "Browser recipient notice payload")
    require(site["core-target-notice-review.json"]==offraw
            and sha(site["engines/sources/quprs-core/quprs-core-workspace.tar.gz"])==off["workspace_sha256"]
            and site["engines/sources/quprs-core/prepare_browser_core_vendor.py"]==(offline/"prepare_browser_core_vendor.py").read_bytes(),
            "Browser recipient source preparation")
    require(PROOF not in original and site.get(PROOF,rawproof)==rawproof,"Browser external relink proof")
    site[PROOF]=rawproof
    # Both Browser and wheel point to the same source and guide. Only the
    # proof generated here is added to the previously prepared recipient site.
    site_zip=io.BytesIO()
    with zipfile.ZipFile(site_zip,"w") as z:
        for n,b in sorted(site.items()):write_member(z,n,b)
    site_bytes=site_zip.getvalue()
    browser={"name":site_name,"sha256":sha(site_bytes),"source_revision":dev,
             "file_count":len(site),"changed_files":sorted(changed),"added_files":sorted(set(site)-set(original)),
             "unchanged_files":len(original)-len(changed),"file_hashes":{n:sha(b) for n,b in site.items()},"wasm":wasm}
    check_site(site_bytes,{"browser":browser,"delivery":delivery})
    require(not out.exists(),"delivery candidate output already exists")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".final-delivery-",dir=out.parent) as tmp:
        stage=Path(tmp)/"delivery";stage.mkdir()
        with zipfile.ZipFile(stage/guide_name,"w") as z:
            for n,b in sorted(guide.items()):write_member(z,n,b)
        delivery["guide_sha256"]=file_sha(stage/guide_name)
        rows={}
        for name,row in sorted(r["wheels"].items()):
            require(Path(name).name==name and name.endswith(".whl"),"wheel filename")
            modified,result=seal_delivery_wheel((dist/name).read_bytes(),name,row,delivery,notice)
            dest=stage/"wheels"/row["platform"]/name
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(modified)
            rows[name]=result
        (stage/site_name).write_bytes(site_bytes)
        d={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":version,"engineering_tree":tree,
           "request_sha256":sha(request_raw),"delivery":delivery,"wheels":rows,"sdist":r["sdist"],"browser":browser,
           "scope":"metadata-only delivery; current recipient evidence and historical external relink delta",
           "third_party_rebuilds":0,"distribution_authorized":False,"publication_authorized":False}
        raw=encode(d)
        pins={"version":version,"request":{"sha256":sha(request_raw)},"source_delivery_url":delivery["source_url"],
              "source_guide_url":delivery["guide_url"],"delivery":{"sha256":sha(raw),
              "guide_sha256":delivery["guide_sha256"],"browser_sha256":browser["sha256"],"browser_source_revision":dev}}
        require(check_receipt(pins,r,raw)==d,"delivery receipt replay")
        (stage/"final-delivery-candidate.json").write_bytes(raw)
        (stage/PROOF).write_bytes(rawproof)
        (stage/"SHA256SUMS").write_text("".join(file_sha(p)+"  "+p.relative_to(stage).as_posix()+"\n"
            for p in sorted(stage.rglob("*")) if p.is_file()))
        stage.rename(out)
    print("FINAL_DELIVERY_CANDIDATE_ONLY",sha(raw),"wheels",len(rows),flush=True)
    return d


def stage_delivery(a,r,z,out):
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
            verify_delta(a,r,d,e,source/r["source_archive"]["name"],dist)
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

def main():
    # Keep the existing stable Pages invocation unchanged.
    if len(sys.argv)==3 and sys.argv[1]!='assemble':
        stage_released_browser(*(Path(x).resolve() for x in sys.argv[1:]))
        return
    import argparse
    import tempfile
    from prepare_admitted_release import api
    from release_relink_delta import load_history,PLATFORMS
    p=argparse.ArgumentParser(description="Assemble a review-only final delivery from staged artifacts")
    p.add_argument("mode",choices=["assemble"])
    p.add_argument("--anchor-tag",required=True)
    for flag in ("request","binding","source","relink","offline","tested-site","prepared-site","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args()
    require(re.fullmatch(r"v\d+\.\d+\.\d+",a.anchor_tag),"stable witness anchor tag required")
    ref=api("git/ref/tags/"+a.anchor_tag)
    require(ref["object"]["type"]=="tag","signed annotated witness anchor required")
    obj=ref["object"]["sha"];commit=api("git/tags/"+obj)["object"]["sha"]
    raw=a.request.read_bytes();r=json.loads(raw)
    require(len(r["wheels"])==4 and {x["platform"] for x in r["wheels"].values()}==PLATFORMS,"wheel inventory")
    with tempfile.TemporaryDirectory(prefix="quprs-delivery-anchor-") as tmp:
        root=Path(tmp)
        history=load_history(a.anchor_tag,commit,obj,root)
        dist=root/"bound";dist.mkdir()
        # The producer retains the existing platform/name layout; use
        # read-only local references, without another wheel archive or copy.
        for n,row in r["wheels"].items():
            require(Path(n).name==n and n.endswith(".whl"),"wheel filename")
            candidate=(a.binding/row["platform"]/n).resolve(strict=True)
            (dist/n).symlink_to(candidate)
        assemble_delivery(history,raw,dist,a.source,a.relink,a.offline,
                          a.tested_site,a.prepared_site,a.out.resolve())


if __name__=="__main__":
    main()
