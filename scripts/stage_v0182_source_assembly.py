#!/usr/bin/env python3
"""Isolated v0.18.2 source and notice assembly; no publication or release rebuild."""
import base64,csv,gzip,hashlib,io,json,os,re,subprocess,sys,tarfile,zipfile
from pathlib import Path
from release_delivery import entries, require, sha, verify_record
from release_relink_delta import load_history, source_inventory, source_delta, native_members, external_members, file_sha, encode
open_zip=zipfile.ZipFile

HEAD="c1ade7c0862bb5f6ab041083e0dfd970362701b1"
BUILD_REVISION="7731cd7a3aaa51415b08fd4e2beedeabecd4a647"
TREE="ad8aa5c7ad7f309782b94486edb78aa51f58a193"
VERSION="0.18.2"
PINS={"native":{"id":15607490981,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-native-rust-source-candidate","sha256":"3c6e779b173ef5c1981abfcec027039ae419535a25d823cf68e02a11a4278e1c"},"sdist":{"id":15608730601,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-sdist","sha256":"25784093e223230b80fe3ee3cc870b2c37c8a0f932018cd9f8aab494a8980e07"},"notice":{"id":15608415463,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-registry-notice-payload","sha256":"28e56fa1896dc827cdacef2e44eec99f257480d4766ef15970c45c2fa8ae119e"},"linux-x64":{"id":15607501757,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-wheels-ubuntu-latest","sha256":"61b174be0cd6b96e23903a94db296e55e47501687e384ed68da4c776c40f1de1"},"linux-arm64":{"id":15608686543,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-wheels-ubuntu-24.04-arm","sha256":"60035933f1cd9a7588f4660916aae2b39e4fac9ad8d453831a6d5e686e872560"},"macos-intel":{"id":15608134596,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-wheels-macos-15-intel","sha256":"d8a9b24877f4965e1db29e1153121aceeb07d3ce4004c74924511ad8427b8f8e"},"macos-arm64":{"id":15609806429,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-wheels-macos-15","sha256":"e8e9f0313dc1a351d3950cfb7a9f25d411ac710e07c5c31a05912603993b9634"},"linux-x64-link":{"id":15608026597,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-wheel-linkage-ubuntu-latest","sha256":"b0de4526c4ebd5177ccbd7835cce771d5596bf4fe51953d3af03e01510e6422b"},"linux-arm64-link":{"id":15608106683,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-wheel-linkage-ubuntu-24.04-arm","sha256":"035eae82b51257e746e29219bbdf9b673fe10527f7fb2a2a16a12d6364af8b5e"},"macos-intel-link":{"id":15608454480,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-wheel-linkage-macos-15-intel","sha256":"27612e128fa9fd045b0b3d81baf79bf367a5237f34ee9e04458f5c77036d8ecd"},"macos-arm64-link":{"id":15611180318,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"quprs-wheel-linkage-macos-15","sha256":"28a640c2c25f86917c2da50e28f48520ca7a5b9aa6f34e3a1685cf575300e3fd"},"browser":{"id":15607516434,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"tested-browser-site","sha256":"4842b62cefded6fd31f219eed2993928d472c42800f4f15719d8806d6b042b9c"},"browser-validation":{"id":15608596048,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"browser-validation","sha256":"416b07435021a0f3d9ad2bffa9f3d970a07fc9f4c75ec00669e1f88a655fced9"},"browser-core":{"id":15607425423,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"quprs-core","sha256":"e5b484e042c47e31fdf0bb6e41fef650fdbe806a23d2f406477297c8da1aa5ba"},"browser-counter":{"id":15608735196,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"quprs-gpmc","sha256":"a24641824079fe1ad569ac0a83013e27084f3c10bd155b6b796cbd4a4e217dc2"},"crate":{"id":15624318882,"run":46915527966,"head":"eac44ae0841e9b7308aab89910c5080d70c89290","attempt":1,"name":"quprs-v0182-crate-admission","sha256":"580e681b0ceec1dc48c1cb05ab922e5c4cba15ea5495f8c70fa0c3cb455581b6"},"relink":{"id":15622799417,"run":46915527966,"head":"eac44ae0841e9b7308aab89910c5080d70c89290","attempt":1,"name":"quprs-v0182-native-relink-witness","sha256":"bb77bb0c6f628bb8e54a2b188bc471b485d52854c631ee7fe03b7fdf96b35013"},"prior":{"id":15433603035,"run":46536569431,"head":"df3bfdd6841c7b43496075b68f4fa4ac671e0996","attempt":1,"name":"quprs-v0181-final-delivery-candidate","sha256":"1110f8860c021b56489a3f7a61de1390b1970fb156343190e188cb9603ce6635"}}
TOOLS={"1.100.1":"20ddd01716a87c0fcf06ae4752d85a4abc15bcdf","1.100.0":"0ef1bc386059596dada8fb65b50425aab2ea637a","1.98.0":"88d9e12ae178fab0fb5cc050a94da85685d449ea"}
PLATFORM_TOOLS={"linux-x64":"1.100.1","linux-arm64":"1.100.1","macos-intel":"1.98.0","macos-arm64":"1.100.0"}
WHEELS={"linux-x64":"6de3a246c777956e8b28ddabbd403c72825131a338fa6d50e8211ad7654c57db","linux-arm64":"0b93816277b5f9d4e0acd2a419a1f9d4d87455146ca913a0ed6861c1f613f0c1","macos-intel":"3c3994b6b93436f6b59d49b4024f5d5e70cd47bcb06944e7e8639e739a15cc00","macos-arm64":"1001f34b1ecf9144639ada63cf08026eecf23c8e84de7b1a680a450ac99466a9"}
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
    require(r["tree"]==TREE and r["revision"]==BUILD_REVISION and r["status"]=="RUST_SOURCE_CANDIDATE_ONLY" and sha(rust)==r["archive"]["sha256"],"current native source")
    sdist=checked(inp,"sdist")
    require(set(sdist)=={r["sdist"]["name"]} and sha(sdist[r["sdist"]["name"]])==r["sdist"]["sha256"],"current sdist")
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
    browser_run=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(PINS["browser"]["run"])))
    require(browser_run["head_sha"]==HEAD and browser_run["head_branch"]=="dev" and browser_run["event"]=="push" and browser_run["workflow_id"]==425159997 and browser_run["path"]==".github/workflows/website-deploy.yml","exact dev Browser producer")
    require(core["build-evidence/Cargo.lock"]==subprocess.check_output(["git","show",HEAD+":rust/Cargo.lock"]),"actual browser lock vs engineering")
    br=json.loads(qa["browser.json"]);cr=json.loads(qa["counter.json"])
    require(br["pass"] is True and br["differential_cases"]==len(br["results"])==38 and cr["pass"] is True and cr["cases"]==len(cr["results"])==48,"actual browser validation results")
    require(all(row[side]["report"]["source_revision"]==HEAD for row in br["results"] for side in ("native","wasm")),"browser validation revision")
    require(browser["source-sha.txt"].decode().strip()==HEAD,"Browser source marker")
    prov=json.loads(browser["build-provenance.json"])
    require(prov["source_sha"]==HEAD,"Browser provenance")
    wasm={n:sha(b) for n,b in browser.items() if n.endswith(".wasm")}
    require(len(wasm)==4,"Browser WASM inventory")
    require(sha(core["web/pkg/quprs_web_bg.wasm"])==wasm["pkg/quprs_web_bg.wasm"],"exact core bytes")
    for name in ("gpmc.wasm","phase.wasm"):
        require(sha(counter[name])==wasm["engines/"+name],"exact counter bytes "+name)
    require(prov["core_wasm_sha256"]==wasm["pkg/quprs_web_bg.wasm"] and prov["gpmc_wasm_sha256"]==wasm["engines/gpmc.wasm"] and prov["phase_wasm_sha256"]==wasm["engines/phase.wasm"],"browser provenance bytes")
    pin=json.loads(Path("scripts/web/rawmocs-release.json").read_text())
    rp=browser["engines/rawmocs-v"+pin["version"]+"/wasm-provenance.json"]
    require(sha(rp)==pin["assets"]["wasm-provenance.json"]["sha256"],"RaWMoCS Browser pin")
    up=json.loads(rp)
    require(up["revision"]==pin["revision"] and up["distribution_sha256"]["rawmocs.wasm"]==wasm["engines/rawmocs-v"+pin["version"]+"/rawmocs.wasm"],"RaWMoCS WASM")
    browser_evidence=dict(status="BROWSER_BYTES_REPLAY_VERIFIED_ONLY",revision=HEAD,tree=TREE,producer_revision=PINS["browser"]["head"],producer_route="exact-dev-push",file_count=len(browser),wasm=wasm,inputs={k:v for k,v in PINS.items() if k.startswith("browser")},distribution_authorized=False,publication_authorized=False)
    (out/"browser-evidence.json").write_bytes(encode(browser_evidence))
    print("BROWSER_BYTES_REPLAY_PASS",len(browser),len(wasm),flush=True)
    # Preserve all approved external native bytes and notices. Current Rust compiler
    # copyrights come from retained exact toolchain sources, or the pinned rustup distribution.
    tools={};toolpayload={};binding=dict(schema=1,status="VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY",revision=HEAD,build_revision=BUILD_REVISION,dev_revision=HEAD,tree=TREE,rust_source_sha256=sha(rust),sdist_sha256=r["sdist"]["sha256"],historical_source_only_sha256=old_source,historical_final_delivery_zip_sha256=PINS["prior"]["sha256"],distribution_authorized=False,publication_authorized=False,errors=[],wheels=[])
    (out/"binding").mkdir()
    with tarfile.open(history["source"],"r:gz") as ht:
        for platform,os_name in PLATFORMS.items():
            x=checked(inp,platform);name,=[n for n in x if n.endswith(".whl")];data=x[name];expected=sha(data)
            require(set(x)=={name} and expected==WHEELS[platform],"exact Ready wheel "+platform)
            link=checked(inp,platform+"-link")
            lr=json.loads(link["registry-notice-receipt.json"])
            require(lr["status"]=="REGISTRY_NOTICE_REPACK_PASS" and lr["tree"]==TREE and lr["wheel"]==name and lr["sha256"]==expected and lr["source_archive_sha256"]==sha(rust) and lr["native_members"]==native_members(data),"exact registry/linkage binding "+platform)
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
            # Same historical toolchain notice route as v0.18.1; identify platform versions from the original build logs and runner image manifests.
            ver=PLATFORM_TOOLS[platform];commit=TOOLS[ver]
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
            e[extname]=encode(dict(tree=TREE,revision=HEAD,build_revision=BUILD_REVISION,historical_review=review,historical_final_wheel_sha256=o["sha256"],original_wheel_sha256=expected,rust_source_sha256=sha(rust),external_exact_identity=ext,notice_files={n:sha(b) for n,b in payload.items()},rust_toolchain={"version":ver,"commit":commit,"scope":"distribution copyright documents; platform version from original build log or runner image manifest; exact compiler reproduction not asserted"},distribution_authorized=False))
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
        manifest=dict(schema=1,status="VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY",tree=TREE,revision=HEAD,build_revision=BUILD_REVISION,historical_source_tree=om["tree"],historical_source_only_sha256=old_source,rust_source_sha256=sha(rust),sources=inventory,external_exact_identity=20,staged_wheels={x["platform"]:x["staged_wheel_sha256"] for x in binding["wheels"]},toolchains={**om.get("toolchains",{}),**tools},distribution_authorized=False,pending=["Final Delivery","independent source and relink review","owner authorization"])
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
