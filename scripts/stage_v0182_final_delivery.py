#!/usr/bin/env python3
"""Final metadata/source delivery candidate. No compilation or publication."""
import base64,csv,email.parser,hashlib,io,json,subprocess,sys,tarfile,tempfile,zipfile
from pathlib import Path
from release_delivery import entries,check_receipt,check_site,check_wheel,verify_record,require,sha,safe
from release_relink_delta import load_history,public_asset,derive_delta,encode,file_sha,native_members,PROOF,RECIPE,ROUTE_FILES
from prepare_admitted_release import api

PINS=json.loads("{\"request\":[15571116026,\"7d8048dfcfc778e078ac895919c4695dc77df7bbe8a0c4143b68977d7b502a26\"],\"offline\":[15571380472,\"b6ef94ca54bc967b148a106bb48f54c7b0925cf31bf48aae8ef1b92172254fa2\"],\"binding\":[15569585307,\"21e580ef76697f4d014ece151d242022f08afabd16c8e38d6bc142e9f8bbd083\"],\"source\":[15569890026,\"c2d7e694540d4e2dd81be611ca0efb0b411659df10c68c7c48ef605e2fd416f9\"],\"delta\":[15569720560,\"abf91d57bf15dfc545d8e861c6e0dfa80fec3f2436e576b39a9301839d10559e\"],\"relink\":[15567264897,\"00173cb4c5320a1bf0059762d01dfc74303b3fa33b92bda7c91ddc8011cb43d9\"],\"browser\":[15567690789,\"350ff2e01aaa79133a4e8ea34f3b60ba5e56d1b67b00cab2a7f946e2a0db16f0\"],\"sdist\":[15563316785,\"e5f6481cca89dc8e55874f5630806cecbf3265d26bf10bd810d29abb7eef5b25\"],\"crate\":[15563381353,\"52607c9dc3722aa35f8a52334d8aeadd3672ad8be1d90b1670892db5b4b22dff\"]}")
PRODUCERS=json.loads("{\"request\":{\"run\":46810403397,\"head\":\"66606a909d93c3e8bb76d8a83133238a64ef001c\",\"name\":\"quprs-v0182-release-request-candidate\"},\"offline\":{\"run\":46810403397,\"head\":\"66606a909d93c3e8bb76d8a83133238a64ef001c\",\"name\":\"quprs-v0182-offline-source-browser-replay\"},\"binding\":{\"run\":46806575336,\"head\":\"3905c27e3fbc6b9b8ed3229750c116e9c8fb25a3\",\"name\":\"quprs-v0182-versioned-binding\"},\"source\":{\"run\":46806575336,\"head\":\"3905c27e3fbc6b9b8ed3229750c116e9c8fb25a3\",\"name\":\"quprs-v0182-versioned-source-only\"},\"delta\":{\"run\":46806575336,\"head\":\"3905c27e3fbc6b9b8ed3229750c116e9c8fb25a3\",\"name\":\"quprs-v0182-browser-byte-replay\"},\"relink\":{\"run\":46804737160,\"head\":\"74571e53b5fa922ec063af1c049a59643b4d1f49\",\"name\":\"quprs-v0182-native-relink-witness\"},\"browser\":{\"run\":46802347083,\"head\":\"2267aaaf7dd413f2af79e3b1bb498a0825c2d8b0\",\"name\":\"tested-browser-site\"},\"sdist\":{\"run\":46794597698,\"head\":\"ec442a4fef126179b8e410d727c109f6a65ea792\",\"name\":\"all-builds-dist-sdist-attempt-1\"},\"crate\":{\"run\":46794597698,\"head\":\"ec442a4fef126179b8e410d727c109f6a65ea792\",\"name\":\"quprs-crate-admission-attempt-1\"}}")
REQUEST="f0e17d960545d4dec56a8bd9cf779d04fb31934604176cb123e5b65031ca4841"
OLD_TAG="v0.18.1"
OLD_COMMIT="1163c4cf6269977f563b1a71725a307cfc911601"
OLD_TAG_OBJECT="b2b4826e2adfe3dea047e6ac45a68591a1bd3dec"
VERSION="0.18.2"
CORE="engines/sources/quprs-core/"
def openpin(inp,key):
    p=inp/(key+".zip");require(file_sha(p)==PINS[key][1],"input ZIP "+key);return zipfile.ZipFile(p)
def hashes(e):return {n:sha(b) for n,b in e.items()}
def add(z,n,b):
    i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.create_system=3;i.external_attr=0o100644<<16;i.compress_type=zipfile.ZIP_DEFLATED;z.writestr(i,b,compresslevel=1)
def makezip(path,e):
    with zipfile.ZipFile(path,"w") as z:
        for n,b in sorted(e.items()):add(z,n,b)
def tarfiles(data):
    result={}
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
        for m in t:
            safe(m.name)
            if m.isdir():continue
            require(m.isfile() and m.name not in result,"unsafe tar member")
            result[m.name]=hashlib.file_digest(t.extractfile(m),"sha256").hexdigest()
    return result
def rewrite(data,old_source,new_source,old_version,new_version):
    return data.replace(old_source.encode(),new_source.encode()).replace(("v"+old_version).encode(),("v"+new_version).encode())
def stage_wheel(data,name,row,out,delivery,notice_add):
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        e=entries(src);meta,=[n for n in e if n.endswith(".dist-info/METADATA")];prefix=meta.removesuffix("METADATA")
        notice=prefix+"licenses/NOTICE.md";rec=prefix+"RECORD";verify_record(e,rec)
        header,sep,body=e[meta].partition(b"\n\n")
        require(sep and b"Project-URL: Corresponding Source," not in header and b"Project-URL: Rebuild and Relink," not in header and b"## Corresponding source and relinking" not in e[notice],"unexpected prior notice pointer")
        e[meta]=header+b"\nProject-URL: Corresponding Source, "+delivery["source_url"].encode()+b"\nProject-URL: Rebuild and Relink, "+delivery["guide_url"].encode()+sep+body
        e[notice]+=notice_add
        lines=io.StringIO(newline="");writer=csv.writer(lines,lineterminator="\n")
        for n,b in sorted(e.items()):
            writer.writerow([n,"",""] if n==rec else [n,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("="),len(b)])
        e[rec]=lines.getvalue().encode();verify_record(e,rec)
        dest=out/"wheels"/row["platform"]/name;dest.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(dest,"w") as z:
            for i in src.infolist():z.writestr(i,b"" if i.is_dir() else e[i.filename],compresslevel=1)
    native=native_members(data);m=email.parser.BytesParser().parsebytes(e[meta]);licenses=m.get_all("License-File",[])
    require(licenses and len(licenses)==len(set(licenses)) and all(prefix+"licenses/"+n in e for n in licenses),"license declaration payload")
    result={"filename":name,"platform":row["platform"],"original_sha256":sha(data),"sha256":file_sha(dest),
        "changed_files":sorted((meta,notice,rec)),"unchanged_files":len(e)-3,"native_members":native,
        "license_file_count":len(licenses),"metadata":meta,"notice":notice}
    check_wheel(data,dest.read_bytes(),result,delivery)
    from pip._vendor.packaging.utils import parse_wheel_filename
    _,_,_,tags=parse_wheel_filename(name);tag=sorted(tags,key=str)[0]
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"installed"
        proc=subprocess.run([sys.executable,"-m","pip","install","--disable-pip-version-check","--no-index","--no-deps","--no-compile","--only-binary=:all:","--target",str(target),"--platform",tag.platform,"--implementation","cp","--python-version","3.11","--abi","abi3",str(dest)],capture_output=True,text=True,timeout=120)
        (out/(row["platform"]+"-install.log")).write_text(proc.stdout+"\n"+proc.stderr)
        require(proc.returncode==0,"recipient wheel install "+proc.stderr)
        for n,b in e.items():
            if n==rec:continue
            require((target/n).is_file() and file_sha(target/n)==sha(b),"installed payload "+n)
    inv={"filename":name,"sha256":result["sha256"],"original_sha256":result["original_sha256"],
         "license_expression":m.get("License-Expression"),"license_files":{n:sha(e[prefix+"licenses/"+n]) for n in licenses},
         "native_members":native,"changed_files":result["changed_files"],"source_delivery":delivery,
         "registry_source_receipt":json.loads(e[prefix+"quprs-registry-source.json"]),
         "external_source_receipt":json.loads(e[prefix+"quprs-external-source-review.json"])}
    print("FINAL_WHEEL_PAYLOAD_INSTALL_PASS",row["platform"],len(e),len(licenses),result["sha256"],flush=True)
    return result,inv

def main(inp,out):
    inp.mkdir(parents=True,exist_ok=False);out.mkdir(parents=True,exist_ok=False)
    for key,(aid,h) in PINS.items():
        p=PRODUCERS[key];r=api("actions/runs/"+str(p["run"]));a=api("actions/artifacts/"+str(aid))
        require(r["head_sha"]==p["head"] and r["status"]=="completed" and r["conclusion"]=="success" and r["run_attempt"]==1 and r["repository"]["full_name"]==r["head_repository"]["full_name"]=="PhysicsQoo/QuPRS","producer "+key)
        require(a["id"]==aid and a["name"]==p["name"] and a["digest"]=="sha256:"+h and not a["expired"] and a["workflow_run"]["id"]==p["run"] and a["workflow_run"]["head_sha"]==p["head"],"artifact "+key)
        with (inp/(key+".zip")).open("xb") as f:subprocess.run(["gh","api","/repos/PhysicsQoo/QuPRS/actions/artifacts/"+str(aid)+"/zip"],stdout=f,check=True,timeout=300)
        with openpin(inp,key) as z:require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"ZIP "+key)
    raw=openpin(inp,"request").read("v"+VERSION+"-release-request-candidate.json")
    require(sha(raw)==REQUEST,"request digest");r=json.loads(raw)
    require(r["version"]==VERSION and r["status"]=="RELEASE_REQUEST_CANDIDATE_ONLY" and r["distribution_authorized"] is False and r["publication_authorized"] is False,"candidate status")
    for label in ("binding","source","relink","sdist"):
        require(r["inputs"][label]=={"artifact_id":PINS[label][0],"zip_sha256":PINS[label][1]},"request input "+label)
    source_name=r["source_archive"]["name"];srcsha=r["source_archive"]["sha256"]
    tree=r["engineering_tree"];dev=r["dev_revision"]
    require(tree=="f8160d53a2a70a8c35958d1eacd3138abd40b73e" and r["revision"]==dev=="ec442a4fef126179b8e410d727c109f6a65ea792" and r["producer_run"]==46794597698,"frozen request identity")
    url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+VERSION+"/"
    guide_name="quprs-v"+VERSION+"-source-delivery.zip";site_name="quprs-v"+VERSION+"-browser-delivery-candidate.zip"
    srcurl=url+source_name;guideurl=url+guide_name
    work=out.parent/"delivery-work";work.mkdir()
    history_dir=work/"history";history_dir.mkdir()
    history=load_history(OLD_TAG,OLD_COMMIT,OLD_TAG_OBJECT,history_dir)
    oldr=json.loads(history["request_raw"]);oldd=json.loads(history["delivery_raw"])
    oldsha=oldr["source_archive"]["sha256"]
    oldsitepath=public_asset(api("releases/tags/"+OLD_TAG),OLD_TAG,oldd["browser"]["name"],oldd["browser"]["sha256"],history_dir)
    oldsite=check_site(oldsitepath.read_bytes(),oldd)
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:oldguide=entries(z)
    source=work/source_name;source.write_bytes(openpin(inp,"source").read(source_name));require(file_sha(source)==srcsha,"source archive")
    bind=openpin(inp,"binding");b=json.loads(bind.read("versioned-binding.json"))
    require(b["tree"]==tree and not b["errors"] and len(b["wheels"])==4,"binding")
    dist=work/"bound";dist.mkdir()
    for name,row in r["wheels"].items():
        rawheel=bind.read(row["platform"]+"/"+name);require(sha(rawheel)==row["sha256"],"bound wheel");(dist/name).write_bytes(rawheel)
    off=openpin(inp,"offline");offraw=off.read("offline-source-browser-replay.json");offr=json.loads(offraw)
    require(sha(offraw)==r["offline_source_browser_receipt_sha256"] and offr["status"]=="V0182_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS"
            and offr["engineering_tree"]==tree and offr["source_archive_sha256"]==srcsha and offr["source_revision"]==dev,"offline receipt")
    relink=openpin(inp,"relink");rr=relink.read("relink-witness.json");w=json.loads(rr)
    require(w["tree"]==tree and w["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and w["modified_wheel_distributed"] is False
            and w["source_sha256"]==offr["native_source_sha256"],"current native relink")
    for line in relink.read("SHA256SUMS").decode().splitlines():
        h,n=line.split(None,1);require(sha(relink.read(n.strip()))==h,"native relink log")
    guide={n:oldguide[n] for n in ROUTE_FILES};guide[RECIPE]=off.read(RECIPE)
    proof=derive_delta(history,r,guide,source,dist)
    proof_raw=encode(proof);guide[PROOF]=proof_raw;guide["relink-witness.json"]=rr
    guide["offline-source-browser-replay.json"]=offraw
    doc=rewrite(oldguide["RELINK.md"],oldsha,srcsha,oldr["version"],VERSION)
    doc=doc.replace(b"The supplied local source reconstruction and configure check succeeded.",b"The current source reconstruction (9 repositories and 13 gitlinks) and Browser offline target resolution succeeded. The configure and external modified-library runtime witness below are historical, not newly executed for this version.")
    doc+=("\n\n## Historical evidence reuse scope\n\nThe external-modified-mpfr-witness.json, external-relink-route.json and source-relink-index.json are preserved from "+OLD_TAG+" with their original identities. The signed intermediate delta is replayed; the original runtime witness belongs to "+proof["witness_origin_tag"]+" (tree "+proof["witness_origin_tree"]+", source "+proof["witness_origin_source_sha256"]+"). The historical source SHA256 is "+oldsha+". The new external-relink-delta.json proves identical external binaries on four platforms and unchanged retained source and recipe members. It does not assert an additional external runtime relink test or historical byte-for-byte rebuild. The current representative Linux x64 native MPFR relink is recorded separately in relink-witness.json. The current source reconstruction script changes only its source/tree/count pins. Explicit current release-owner review is still required.\n").encode()
    guide["RELINK.md"]=doc;guide["SOURCE_DELIVERY.md"]=doc
    makezip(out/guide_name,guide)
    delivery={"source_url":srcurl,"source_sha256":srcsha,"guide_url":guideurl,"guide_sha256":file_sha(out/guide_name),
        "public_source_verified":False,"external_relink_witness_sha256":proof["historical_witness_sha256"],
        "external_relink_delta_sha256":sha(proof_raw)}
    require(proof.get("witness_origin_tag")=="v0.18.0","original external witness scope")
    print("HISTORICAL_EXTERNAL_RELINK_DELTA_CANDIDATE_PASS",len(proof["retained_source_members"]),sum(map(len,proof["external_native_members"].values())),sha(proof_raw),"witness_origin",proof["witness_origin_tag"],flush=True)
    # Start with exact validated dev site; carry only proven historical additions.
    with openpin(inp,"browser") as z:site=entries(z)
    original=hashes(site);dr=json.loads(openpin(inp,"delta").read("browser-evidence.json"))
    require(dr["status"]=="BROWSER_BYTES_REPLAY_VERIFIED_ONLY" and dr["tree"]==tree and dr["revision"]==dev and dr["inputs"]["browser"]["sha256"]==PINS["browser"][1] and dr["inputs"]["browser"]["id"]==PINS["browser"][0],"browser replay")
    wasm={n:h for n,h in original.items() if n.endswith(".wasm")}
    require(wasm==dr["wasm"] and len(wasm)==4,"browser binary replay")
    for n,h in wasm.items():
        if n=="engines/gpmc.wasm" or n.endswith("/rawmocs.wasm"):require(oldd["browser"]["wasm"][n]==h,"external Browser WASM drift")
    require(offr["core_wasm_sha256"]==wasm["pkg/quprs_web_bg.wasm"] and site["source-sha.txt"].decode().strip()==dev,"browser source identity")
    gpmc="engines/sources/gpmc-mpfr-browser-source.tar.gz"
    require(tarfiles(oldsite[gpmc])==tarfiles(site[gpmc]) and len(tarfiles(site[gpmc]))==151,"GPMC source content")
    oldcore=json.loads(oldsite["core-target-notice-review.json"])
    old_payload=oldcore.get("notice_payload",oldcore.get("payload"))
    require(set(offr["notice_payload"])==set(old_payload) and len(offr["notice_payload"])==93 and offr["normal_registry_components"]==oldcore["normal_registry_components"],"core dependency and notice replay")
    additions={}
    for n,h in offr["notice_payload"].items():
        val=off.read(n);require(sha(val)==h,"current core notice "+n)
        if not n.startswith("licenses/quprs-core/toolchain/"):require(h==sha(oldsite[n])==old_payload[n],"retained core notice "+n)
        additions[n]=val
    em=json.loads(oldsite["emscripten-runtime-notices.json"])
    for n,h in em["files"].items():
        require(sha(oldsite[n])==h,"historical Emscripten "+n);additions[n]=oldsite[n]
    additions["emscripten-runtime-notices.json"]=oldsite["emscripten-runtime-notices.json"]
    supplement=CORE+"browser-lock-source-supplement.zip";additions[supplement]=oldsite[supplement]
    require(sha(additions[supplement])=="2b26cc9d7b9396a47ec5a5fe4e6d6c4907f6aaa534179205d0796998f99e7404","approved supplement identity")
    workspace=off.read("quprs-core-workspace.tar.gz")
    require(sha(workspace)==offr["workspace_sha256"],"current workspace")
    additions[CORE+"quprs-core-workspace.tar.gz"]=workspace
    additions[CORE+"prepare_browser_core_vendor.py"]=off.read("prepare_browser_core_vendor.py")
    recipe=rewrite(oldsite[CORE+"REBUILD.md"],oldsha,srcsha,oldr["version"],VERSION)
    recipe=recipe.replace(oldr["dev_revision"].encode(),dev.encode()).replace(oldcore.get("native_source_sha256",oldcore["source_archive_sha256"]).encode(),offr["native_source_sha256"].encode())
    require(srcurl.encode() in recipe and dev.encode() in recipe and offr["native_source_sha256"].encode() in recipe,"core recipient recipe")
    additions[CORE+"REBUILD.md"]=recipe
    additions["core-target-notice-review.json"]=offraw
    additions["SOURCE_DELIVERY.md"]=doc
    additions["source-relink-index.json"]=oldguide["source-relink-index.json"]
    additions["external-relink-delta.json"]=proof_raw
    old_inventory=oldsite["third-party-manifest.json"]
    additions["historical-third-party-manifest.json"]=old_inventory
    third=rewrite(oldsite["THIRD_PARTY_NOTICES.md"],oldsha,srcsha,oldr["version"],VERSION)
    third+=b"\nThe historical-third-party-manifest.json and source-relink-index.json retain prior evidence with original identities. Current hashes are in third-party-manifest.json and external-relink-delta.json.\n"
    additions["THIRD_PARTY_NOTICES.md"]=third
    oldbase=subprocess.check_output(["git","show",oldr["dev_revision"]+":NOTICE.md"],timeout=60)
    newbase=subprocess.check_output(["git","show",dev+":NOTICE.md"],timeout=60)
    require(oldsite["NOTICE.md"].startswith(oldbase) and site["NOTICE.md"]==newbase,"exact historical and current notice bases")
    suffix=rewrite(oldsite["NOTICE.md"][len(oldbase):],oldsha,srcsha,oldr["version"],VERSION)
    marker=b"\n\n## Corresponding source and relinking"
    start=suffix.index(marker);end=suffix.index(b"\n\n## Emscripten browser runtime",start)
    notice_add=suffix[start:end]
    require(srcurl.encode() in notice_add and guideurl.encode() in notice_add,"wheel notice pointers")
    site["NOTICE.md"]+=suffix
    require(not set(additions)&set(original),"site addition collision")
    require(set(oldsite)-set(original)==set(additions)|{"third-party-manifest.json","DISTRIBUTION_PROVENANCE.json"},"historical supplemental inventory")
    site.update(additions)
    rows={};wheelinv={}
    for name,row in sorted(r["wheels"].items()):
        result,inv=stage_wheel((dist/name).read_bytes(),name,row,out,delivery,notice_add)
        rows[name]=result;wheelinv[row["platform"]]=inv
    sd=openpin(inp,"sdist").read(r["sdist"]["name"]);require(sha(sd)==r["sdist"]["sha256"],"sdist")
    crate=openpin(inp,"crate");cr=crate.read("quprs-"+VERSION+".crate");crr=json.loads(crate.read("crate-admission.json"))
    require(sha(cr)==crr["sha256"]==offr["crate"]["sha256"] and crr["tree"]==tree,"crate")
    historical=json.loads(old_inventory);components=historical["distributions"]["browser"]["components"]
    # Preserve prior detailed component source mapping; rebind only changed identities.
    for component in components:
        name=component["component"]
        if name=="QuPRS browser core":
            component.update(sha256=wasm["pkg/quprs_web_bg.wasm"],source_revision=dev,review="current offline source and target notices verified; owner review pending")
        elif name=="GPMC browser":
            require(component["sha256"]==wasm["engines/gpmc.wasm"],"GPMC")
            component.update(source_sha256=sha(site[gpmc]),review="unchanged WASM; all 151 source member hashes unchanged")
        elif name=="RaWMoCS browser":
            require(component["sha256"]==next(h for n,h in wasm.items() if n.endswith("/rawmocs.wasm")),"RaWMoCS")
        elif name=="QuPRS phase bridge":
            component.update(sha256=wasm["engines/phase.wasm"],source_revision=dev,review="current exact tested first-party phase bridge; current source and toolchain capture")
        else:raise ValueError("unknown component "+name)
    inventory={"schema":1,"status":"UNIFIED_DISTRIBUTION_INVENTORY_ONLY","version":VERSION,"engineering_tree":tree,
        "request_sha256":REQUEST,"delivery":delivery,"inputs":PINS,"historical_inventory_sha256":sha(old_inventory),
        "native_source":{"sha256":srcsha,"historical_retained_members":proof["retained_source_members"],"current_native_relink":w,
                         "historical_external_relink_delta_sha256":sha(proof_raw)},
        "distributions":{"python_wheels":wheelinv,"python_sdist":{"sha256":sha(sd),"members":tarfiles(sd)},
            "rust_crate":{"sha256":sha(cr),"members":tarfiles(cr),"source_scope":offr["crate"]},
            "browser":{"source_revision":dev,"build_provenance":json.loads(site["build-provenance.json"]),
                "components":components,"site_files_before_manifest_and_provenance":hashes(site),
                "core_notice_receipt_sha256":sha(offraw),"public_delivery_verified":False}},
        "emscripten_runtime":em,"distribution_authorized":False,"publication_authorized":False,"third_party_rebuilds":0,
        "remaining":["explicit applicable license and historical evidence review","public source delivery","signed owner approval and publication"]}
    site["third-party-manifest.json"]=encode(inventory)
    site["DISTRIBUTION_PROVENANCE.json"]=encode({"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","engineering_tree":tree,
        "source_revision":dev,"delivery":delivery,"tested_site_zip_sha256":PINS["browser"][1],"historical_site_sha256":oldd["browser"]["sha256"],
        "original_files":original,"added_files_before_provenance":{n:sha(site[n]) for n in site if n not in original},
        "publication_authorized":False})
    final=hashes(site);changed={n for n,h in original.items() if final[n]!=h}
    require(changed=={"NOTICE.md"} and all(final[n]==h for n,h in wasm.items()),"tested site runtime mutation")
    makezip(out/site_name,site)
    d={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":VERSION,"engineering_tree":tree,"request_sha256":REQUEST,
        "inputs":PINS,"delivery":delivery,"wheels":rows,"sdist":r["sdist"],"browser":{"name":site_name,"sha256":file_sha(out/site_name),
        "source_revision":dev,"file_count":len(final),"changed_files":sorted(changed),"added_files":sorted(set(final)-set(original)),
        "unchanged_files":len(original)-len(changed),"file_hashes":final,"wasm":wasm},
        "scope":"metadata-only wheel replacements, recipient install payload checks, historical external relink delta and exact tested Browser runtime; not publication approval",
        "third_party_rebuilds":0,"distribution_authorized":False,"publication_authorized":False}
    raw=encode(d);(out/"final-delivery-candidate.json").write_bytes(raw)
    # Review-only replay with derived digest pins, not an owner approval.
    pins={"version":VERSION,"request":{"sha256":REQUEST},"source_delivery_url":srcurl,"source_guide_url":guideurl,
          "delivery":{"sha256":sha(raw),"guide_sha256":delivery["guide_sha256"],"browser_sha256":d["browser"]["sha256"],"browser_source_revision":dev}}
    require(check_receipt(pins,r,raw)==d,"delivery replay")
    require(check_site((out/site_name).read_bytes(),d)==site,"site replay")
    (out/"external-relink-delta.json").write_bytes(proof_raw)
    (out/"SHA256SUMS").write_text("\n".join(file_sha(p)+"  "+p.relative_to(out).as_posix() for p in sorted(out.rglob("*")) if p.is_file() and p.name!="SHA256SUMS")+"\n")
    print("FINAL_DELIVERY_CANDIDATE_ONLY",sha(raw),"guide",delivery["guide_sha256"],"browser",d["browser"]["sha256"],"files",len(final),"wheels",len(rows),"proof",sha(proof_raw),flush=True)

if __name__=="__main__":main(*(Path(x).resolve() for x in sys.argv[1:3]))
