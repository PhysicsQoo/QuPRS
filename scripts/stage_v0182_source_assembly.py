#!/usr/bin/env python3
"""Isolated v0.18.2 source and notice assembly; no publication or release rebuild."""
import base64,csv,gzip,hashlib,io,json,os,re,subprocess,sys,tarfile,zipfile
from pathlib import Path
from release_delivery import entries, require, sha, verify_record
from release_relink_delta import load_history, source_inventory, source_delta, native_members, external_members, file_sha, encode
from release_collect import open_zip
from capture_release_toolchain import verify_browser_capture
from release_native_chain import verify_capture

HEAD="56ab39304403829b20e26dfa0ef045be57938f25"
TREE="4230cd3c81fd970819958564a8abdc8b3f312842"
VERSION="0.18.2"
PINS=json.loads("{\"native\":{\"id\":15587012845,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-native-rust-source-candidate-attempt-1\",\"sha256\":\"b4f43ab2e8b97a8d4f839b2aa30bac72e4d49d8fe8e4823a147463be902f69c4\"},\"crate\":{\"id\":15586866468,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-crate-admission-attempt-1\",\"sha256\":\"1973f89d8392ec96f8643c50ef6e92865aefc21b6a46da0a8db107f4072a585f\"},\"sdist\":{\"id\":15587012861,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-sdist-attempt-1\",\"sha256\":\"d0e79167f322290b7619b01094252f90ad1054d4f01d5377f50bce16d6abde3c\"},\"notice\":{\"id\":15587541806,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-registry-notice-payload-attempt-1\",\"sha256\":\"9c2b3f3bbfbb3484a4f69eb4da858751092083e8141ffe0b3de51a44eca2b6fb\"},\"linux-x64\":{\"id\":15586683112,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-wheels-ubuntu-latest-attempt-1\",\"sha256\":\"1df9857dc52ad12c32ccd5f650b8453f271f9732256290b16ed4ce151928efc4\"},\"linux-arm64\":{\"id\":15587492953,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-wheels-ubuntu-24.04-arm-attempt-1\",\"sha256\":\"8dea4e5b631a0b5b88d296a433d9e8c15369b6b49a251fdb2f82882a44c4d5fb\"},\"macos-intel\":{\"id\":15587940960,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-wheels-macos-15-intel-attempt-1\",\"sha256\":\"83cd8a8062033656025111b820abf71c4f9bcd28cca2a4b4c03789c8cdabd3e5\"},\"macos-arm64\":{\"id\":15588500268,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-wheels-macos-15-attempt-1\",\"sha256\":\"fb4dda1d2cb4660124fb3df17404fb4a20afe192cb9ed048905ed6340627d66b\"},\"linux-x64-link\":{\"id\":15588085651,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-wheel-linkage-ubuntu-latest-attempt-1\",\"sha256\":\"b4a8208e33110d33a18f311061f2366019987d803420cfb20e48694985af0693\"},\"linux-arm64-link\":{\"id\":15586268004,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-wheel-linkage-ubuntu-24.04-arm-attempt-1\",\"sha256\":\"0da7b864b445a4eb304bbe25b4cd0ddeb0d21387d0dafc4b69c33762f47afee8\"},\"macos-intel-link\":{\"id\":15588195347,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-wheel-linkage-macos-15-intel-attempt-1\",\"sha256\":\"4bec77a70bd0d92597a2994363693eca58c9c7e49f200f01070d5f45b48fdd9f\"},\"macos-arm64-link\":{\"id\":15586623994,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-wheel-linkage-macos-15-attempt-1\",\"sha256\":\"17963ff9770f94a2d23beb8581492f9deec9f6f2c31a19888d528ca148dc8aef\"},\"browser\":{\"id\":15587476079,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"tested-browser-site\",\"sha256\":\"67293f47c90e42094c4512ee5032b833ec76091819c70c4b980e8138e4373c26\"},\"browser-validation\":{\"id\":15586158111,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"browser-validation\",\"sha256\":\"54a6219a77081e2d25e24992e8d17047b8f56b6d440c021bf39896ae274395fd\"},\"browser-core\":{\"id\":15586132609,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-core\",\"sha256\":\"75d9c6ea0bd9f0f28eba23920741c024244453f1e53f9f15e7f607cb84b1d646\"},\"browser-counter\":{\"id\":15586177712,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-gpmc\",\"sha256\":\"78de5d425049e1ba670651dd4735233eabadd02051218a281732a21ae912c45a\"},\"relink\":{\"id\":15591710026,\"run\":46854095265,\"head\":\"e707208198c53bdf05918dffb9939f8a676a8981\",\"attempt\":1,\"name\":\"quprs-v0182-native-relink-witness\",\"sha256\":\"344d6a436e1392a6d85dbf8943c6de7ba607176e868ae5b107caa54c95db0246\"},\"prior\":{\"id\":15433603035,\"run\":46536569431,\"head\":\"df3bfdd6841c7b43496075b68f4fa4ac671e0996\",\"attempt\":1,\"name\":\"quprs-v0181-final-delivery-candidate\",\"sha256\":\"1110f8860c021b56489a3f7a61de1390b1970fb156343190e188cb9603ce6635\"},\"promotion-recipe\":{\"id\":15586294007,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-release-recipe-attempt-1\",\"sha256\":\"1b55d86bf694db5ee02e162ee87daa8eba96f71179b4ee48d681d9b864f3dbb3\"}}")
PLATFORMS={"linux-x64":"ubuntu-latest","linux-arm64":"ubuntu-24.04-arm","macos-intel":"macos-15-intel","macos-arm64":"macos-15"}
OLD_TAG="v0.18.1"
OLD_COMMIT="1163c4cf6269977f563b1a71725a307cfc911601"
OLD_OBJECT="b2b4826e2adfe3dea047e6ac45a68591a1bd3dec"

def checked(root,key):
    p=root/(key+".zip")
    require(file_sha(p)==PINS[key]["sha256"],"input ZIP "+key)
    with open_zip(p) as z:
        require(z.testzip() is None,"CRC "+key)
        return entries(z)

def run(*args):
    return subprocess.check_output(args,text=True,timeout=180).strip()

def download(root):
    runs={}
    for key,p in PINS.items():
        if p["run"] not in runs:
            runs[p["run"]]=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(p["run"])))
        r=runs[p["run"]]
        require(r["status"]=="completed" and r["conclusion"]=="success" and r["head_sha"]==p["head"] and r["run_attempt"]==p["attempt"] and r["repository"]["full_name"]==r["head_repository"]["full_name"]=="PhysicsQoo/QuPRS","run identity "+key)
        a=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/artifacts/"+str(p["id"])))
        require(a["id"]==p["id"] and a["name"]==p["name"] and a["digest"]=="sha256:"+p["sha256"] and not a["expired"] and a["workflow_run"]["id"]==p["run"] and a["workflow_run"]["head_sha"]==p["head"],"artifact identity "+key)
        with (root/(key+".zip")).open("xb") as f:
            subprocess.run(["gh","api","/repos/PhysicsQoo/QuPRS/actions/artifacts/"+str(p["id"])+"/zip"],stdout=f,check=True,timeout=300)
        require(file_sha(root/(key+".zip"))==p["sha256"],"download bytes "+key)

def main(inp,out):
    inp.mkdir();out.mkdir()
    require(run("git","rev-parse",HEAD+"^{tree}")==TREE,"engineering tree")
    download(inp)
    historical=inp/"history";historical.mkdir()
    history=load_history(OLD_TAG,OLD_COMMIT,OLD_OBJECT,historical)
    old=json.loads(history["delivery_raw"]);old_request=json.loads(history["request_raw"])
    old_source=old_request["source_archive"]["sha256"]
    om,omraw=source_inventory(history["source"],old_source,old_request["engineering_tree"])
    prior=checked(inp,"prior")
    require(prior["final-delivery-candidate.json"]==history["delivery_raw"],"historical delivery bytes")
    src=checked(inp,"native");r=json.loads(src["source-candidate.json"]);rust=src[r["archive"]["name"]]
    require(r["tree"]==TREE and r["revision"]==HEAD and r["status"]=="RUST_SOURCE_CANDIDATE_ONLY" and sha(rust)==r["archive"]["sha256"],"current native source")
    sdist=checked(inp,"sdist");sr=json.loads(sdist["build-receipt.json"])
    require(sr["checkout"]["revision"]==HEAD and sr["checkout"]["tree"]==TREE and sr["package"]["sha256"]==r["sdist"]["sha256"]==sha(sdist[r["sdist"]["name"]]),"current sdist")
    crate=checked(inp,"crate");cr=json.loads(crate["crate-admission.json"])
    require(cr["revision"]==HEAD and cr["tree"]==TREE and cr["status"]=="CRATE_ADMISSION_PASS" and sha(crate["quprs-"+VERSION+".crate"])==cr["sha256"],"current crate")
    relink=checked(inp,"relink");rr=json.loads(relink["relink-witness.json"])
    require(rr["tree"]==TREE and rr["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and rr["source_sha256"]==sha(rust) and rr["modified_wheel_distributed"] is False,"current native relink")
    for line in relink["SHA256SUMS"].decode().splitlines():
        h,n=line.split(None,1);require(sha(relink[n.strip()])==h,"relink digest")
    require(b"QUPRS_RELINK_API_PASS" in relink["original.log"] and b"QUPRS_RELINK_API_PASS" in relink["modified.log"] and b"QUPRS_TEST_ONLY_MPFR_RELINK" not in relink["original.log"] and b"QUPRS_TEST_ONLY_MPFR_RELINK" in relink["modified.log"],"relink runtime markers")
    require(relink["assembly-revision.txt"].decode().strip()==PINS["relink"]["head"],"relink producer")
    (out/"relink").mkdir()
    for n,b in relink.items():
        require("/" not in n,"relink member");(out/"relink"/n).write_bytes(b)
    # Validate actual Browser bytes against exact-engineering captures, not the assembly HEAD.
    browser=checked(inp,"browser");qa=checked(inp,"browser-validation");core=checked(inp,"browser-core");counter=checked(inp,"browser-counter")
    recipe=checked(inp,"promotion-recipe")
    checkout=json.loads(recipe["promotion-checkout.json"])
    require(checkout["status"]=="PROMOTION_CHECKOUT_VERIFIED_ONLY" and checkout["revision"]==HEAD and checkout["tree"]==TREE and checkout["event"]=="pull_request","promotion identity")
    browser_run=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(PINS["browser"]["run"])))
    require(browser_run["head_sha"]==HEAD and browser_run["head_branch"]=="dev" and browser_run["event"]=="push" and browser_run["workflow_id"]==425159997 and browser_run["path"]==".github/workflows/website-deploy.yml","exact dev Browser producer")
    require(core["build-evidence/Cargo.lock"]==recipe["rust/Cargo.lock"],"actual browser lock vs Ready recipe")
    br=json.loads(qa["browser.json"]);cr=json.loads(qa["counter.json"])
    require(br["pass"] is True and br["differential_cases"]==len(br["results"])==38 and cr["pass"] is True and cr["cases"]==len(cr["results"])==48,"actual browser validation results")
    require(all(row[side]["report"]["source_revision"]==HEAD for row in br["results"] for side in ("native","wasm")),"browser validation revision")
    require(browser["source-sha.txt"].decode().strip()==HEAD,"Browser source marker")
    prov=json.loads(browser["build-provenance.json"])
    require(prov["source_sha"]==HEAD,"Browser provenance")
    wasm={n:sha(b) for n,b in browser.items() if n.endswith(".wasm")}
    require(len(wasm)==4,"Browser WASM inventory")
    for component, archive, names in [("browser-core",core,["pkg/quprs_web_bg.wasm"]),("browser-counter",counter,["engines/gpmc.wasm","engines/phase.wasm"])]:
        key=component+"-toolchain.json"
        raw=[v for n,v in archive.items() if Path(n).name==key]
        require(len(raw)==1 and raw[0]==qa[key],"Browser capture source")
        verify_browser_capture(json.loads(raw[0]),component,HEAD,TREE,{n:wasm[n] for n in names})
    pin=json.loads(Path("scripts/web/rawmocs-release.json").read_text())
    rp=browser["engines/rawmocs-v"+pin["version"]+"/wasm-provenance.json"]
    require(sha(rp)==pin["assets"]["wasm-provenance.json"]["sha256"] and rp==qa["upstream-rawmocs-wasm-provenance.json"],"RaWMoCS Browser pin")
    up=json.loads(rp)
    require(up["revision"]==pin["revision"] and up["distribution_sha256"]["rawmocs.wasm"]==wasm["engines/rawmocs-v"+pin["version"]+"/rawmocs.wasm"],"RaWMoCS WASM")
    browser_evidence=dict(status="BROWSER_BYTES_REPLAY_VERIFIED_ONLY",revision=HEAD,tree=TREE,producer_revision=PINS["browser"]["head"],producer_route="exact-dev-push",promotion_recipe=PINS["promotion-recipe"],file_count=len(browser),wasm=wasm,inputs={k:v for k,v in PINS.items() if k.startswith("browser")},distribution_authorized=False,publication_authorized=False)
    (out/"browser-evidence.json").write_bytes(encode(browser_evidence))
    print("BROWSER_BYTES_REPLAY_PASS",len(browser),len(wasm),flush=True)
    # Preserve all approved external native bytes and notices. Current Rust compiler
    # copyrights come from retained exact toolchain sources, or the pinned rustup distribution.
    tools={};toolpayload={};binding=dict(schema=1,status="VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY",revision=HEAD,build_revision=HEAD,dev_revision=HEAD,tree=TREE,rust_source_sha256=sha(rust),sdist_sha256=r["sdist"]["sha256"],historical_source_only_sha256=old_source,historical_final_delivery_zip_sha256=PINS["prior"]["sha256"],distribution_authorized=False,publication_authorized=False,errors=[],wheels=[])
    (out/"binding").mkdir()
    with tarfile.open(history["source"],"r:gz") as ht:
        for platform,os_name in PLATFORMS.items():
            x=checked(inp,platform);br=json.loads(x["build-receipt.json"]);name=br["package"]["name"];data=x[name];expected=sha(data)
            require(br["checkout"]["revision"]==HEAD and br["checkout"]["tree"]==TREE and br["platform"]==os_name and br["package"]["sha256"]==expected,"wheel receipt "+platform)
            link=checked(inp,platform+"-link");env=json.loads(link["toolchain-environment.json"])
            with open_zip(inp/(platform+"-link.zip")) as z:
                verify_capture(z,{"native-linkage.json","registry-notice-receipt.json"},"wheel","wheel-"+os_name,HEAD,TREE,{name:expected})
            nm=native_members(data);ext=external_members(nm)
            o=next(v for v in old["wheels"].values() if v["platform"]==platform)
            before=prior["wheels/"+platform+"/"+o["filename"]]
            require(sha(before)==o["sha256"] and native_members(before)==o["native_members"] and ext==external_members(o["native_members"]),"historical external native drift "+platform)
            if platform=="linux-x64":require(rr["original_wheel_sha256"]==expected,"relink original wheel")
            with open_zip(io.BytesIO(before)) as z:olde=entries(z)
            with open_zip(io.BytesIO(data)) as z:e=entries(z);infos=z.infolist()
            orig=dict(e);meta,=[n for n in e if n.endswith(".dist-info/METADATA")];prefix=meta.removesuffix("METADATA");record=prefix+"RECORD"
            verify_record(e,record);require(not any(n in e for n in (record+".jws",record+".p7s")),"signed wheel")
            nr=json.loads(e[prefix+"quprs-registry-source.json"])
            require(nr["tree"]==TREE and nr["source_archive_sha256"]==sha(rust),"registry source binding")
            oldprefix=o["metadata"].removesuffix("METADATA");review=json.loads(olde[oldprefix+"quprs-external-source-review.json"])
            require(review["external_exact_identity"]==ext,"prior review identity")
            payload={}
            for n,h in review["notice_files"].items():
                if n.startswith("third-party/external-candidates/"):
                    b=olde[oldprefix+"licenses/"+n];require(sha(b)==h,"historical notice digest");payload[n]=b
            require(payload,"external notice inventory")
            rv=env["tools"]["rustc"]["version"]
            ver=re.search(r"^release: ([0-9.]+)$",rv,re.M).group(1)
            commit=re.search(r"^commit-hash: ([a-f0-9]{40})$",rv,re.M).group(1)
            require(ver not in tools or tools[ver]==commit,"toolchain identity collision")
            if ver not in tools:
                tools[ver]=commit;docs={}
                prior_tools=om.get("toolchains",{})
                if prior_tools.get(ver)==commit:
                    for n,h in om["sources"].items():
                        if n.startswith("toolchain/rust-"+ver+"/"):
                            b=ht.extractfile(n).read();require(sha(b)==h,"retained toolchain document")
                            docs[Path(n).name]=b
                if not {"COPYRIGHT.html","COPYRIGHT-library.html"}<=set(docs):
                    subprocess.run(["rustup","toolchain","install",ver,"--profile","minimal"],check=True,timeout=300)
                    require("commit-hash: "+commit in run("rustc","+"+ver,"-vV"),"Rust toolchain pin")
                    sysroot=Path(run("rustc","+"+ver,"--print","sysroot"))
                    docs={n.name:n.read_bytes() for n in (sysroot/"share/doc/rust").glob("COPYRIGHT*.html") if n.is_file()}
                require({"COPYRIGHT.html","COPYRIGHT-library.html"}<=set(docs),"Rust copyrights")
                toolpayload[ver]=docs
            for n,b in toolpayload[ver].items():payload["third-party/rust-toolchain/"+ver+"/"+n]=b
            header,sep,body=e[meta].partition(b"\n\n");require(sep and b"\nVersion: 0.18.2\n" in header+b"\n","metadata version")
            added={}
            for n,b in sorted(payload.items()):
                dest=prefix+"licenses/"+n
                if dest in e:
                    require(e[dest]==b,"notice collision");continue
                e[dest]=b;added[dest]=sha(b);header+=b"\nLicense-File: "+n.encode()
            e[meta]=header+sep+body
            extname=prefix+"quprs-external-source-review.json"
            require(extname not in e,"unexpected pre-existing external review")
            e[extname]=encode(dict(tree=TREE,revision=HEAD,build_revision=HEAD,historical_review=review,historical_final_wheel_sha256=o["sha256"],original_wheel_sha256=expected,rust_source_sha256=sha(rust),external_exact_identity=ext,notice_files={n:sha(b) for n,b in payload.items()},rust_toolchain={"version":ver,"commit":commit,"scope":"distribution copyright documents; historical compiler reproduction not asserted"},distribution_authorized=False))
            added[extname]=sha(e[extname])
            lines=io.StringIO(newline="");writer=csv.writer(lines,lineterminator="\n")
            for n,b in sorted(e.items()):writer.writerow((n,"","") if n==record else (n,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("="),len(b)))
            e[record]=lines.getvalue().encode();verify_record(e,record)
            dest=out/"binding"/platform/name;dest.parent.mkdir()
            with zipfile.ZipFile(dest,"w") as z:
                for i in infos:z.writestr(i,b"" if i.is_dir() else e[i.filename],compresslevel=1)
                for n in sorted(added):
                    i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.create_system=3;i.external_attr=0o100644<<16;i.compress_type=zipfile.ZIP_DEFLATED;z.writestr(i,e[n],compresslevel=1)
            with open_zip(dest) as z:
                actual=entries(z);require(actual==e and all(actual[n]==b for n,b in orig.items() if n not in (meta,record)),"original payload changed")
                oldinfos={i.filename:(i.external_attr,i.create_system) for i in infos}
                require(all((z.getinfo(n).external_attr,z.getinfo(n).create_system)==v for n,v in oldinfos.items()),"original modes changed")
            require(native_members(dest.read_bytes())==nm,"native change")
            binding["wheels"].append(dict(platform=platform,wheel=name,versioned_wheel=expected,staged_wheel_sha256=file_sha(dest),external_unchanged=ext,external_changed={},native_members=nm,notice_count=len(payload),rust_toolchain=ver,added_members=added))
            print("DELTA_WHEEL_PASS",platform,len(ext),len(added),file_sha(dest),flush=True)
        bind=encode(binding);(out/"binding/versioned-binding.json").write_bytes(bind)
        replace={"BUILD-INPUTS.md":b"# QuPRS v0.18.2 corresponding source candidate\n\nExact new first-party source and locked vendor inputs; unchanged historical external source inputs retained byte-for-byte. Review only, no distribution authorization.\n","provenance/rust-receipt.json":encode(r),"provenance/versioned-binding.json":bind,"rust/quprs-native-rust-source-candidate.tar.gz":rust,"provenance/v0181-source-only-manifest.json":omraw,"provenance/v0182-relink-witness.json":relink["relink-witness.json"],"provenance/v0182-crate-admission.json":crate["crate-admission.json"]}
        retained={n:h for n,h in om["sources"].items() if n not in {"BUILD-INPUTS.md","provenance/rust-receipt.json","provenance/versioned-binding.json","rust/quprs-native-rust-source-candidate.tar.gz"}}
        for ver,docs in toolpayload.items():
            for n,b in docs.items():
                path="toolchain/rust-"+ver+"/"+n
                if path in retained:require(retained[path]==sha(b),"retained toolchain drift")
                else:replace[path]=b
        require(not set(retained)&set(replace),"source collision")
        inventory={**retained,**{n:sha(b) for n,b in replace.items()}}
        manifest=dict(schema=1,status="VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY",tree=TREE,revision=HEAD,build_revision=HEAD,historical_source_tree=om["tree"],historical_source_only_sha256=old_source,rust_source_sha256=sha(rust),sources=inventory,external_exact_identity=20,staged_wheels={x["platform"]:x["staged_wheel_sha256"] for x in binding["wheels"]},toolchains={**om.get("toolchains",{}),**tools},distribution_authorized=False,pending=["Final Delivery","independent source and relink review","owner authorization"])
        source_delta(om,omraw,manifest,"0.18.1",VERSION,old_source)
        raw=encode(manifest);(out/"source").mkdir();dest=out/"source/quprs-v0.18.2-source-only-candidate.tar.gz"
        def add(t,n,b):
            i=tarfile.TarInfo(n);i.mode=0o644;i.size=len(b);t.addfile(i,io.BytesIO(b))
        with dest.open("xb") as f,gzip.GzipFile(fileobj=f,filename="",mtime=0,compresslevel=1) as gz,tarfile.open(fileobj=gz,mode="w|") as t:
            for n,h in sorted(retained.items()):
                b=ht.extractfile(n).read();require(sha(b)==h,"historical retained bytes");add(t,n,b)
            for n,b in sorted(replace.items()):add(t,n,b)
            add(t,"source-only-manifest.json",raw)
        m,replay=source_inventory(dest,file_sha(dest),TREE);require(m==manifest and replay==raw,"source replay")
        (out/"source/versioned-source-only-manifest.json").write_bytes(raw)
        (out/"source/SHA256SUMS").write_text(file_sha(dest)+"  "+dest.name+"\n")
        print("SOURCE_DELTA_CANDIDATE_PASS",len(retained),len(inventory),file_sha(dest),flush=True)

if __name__=="__main__":
    main(*(Path(x).resolve() for x in sys.argv[1:]))
