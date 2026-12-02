#!/usr/bin/env python3
"""v0.18.2 offline recipient source, notice and install replay; no release builds."""
import hashlib,io,json,os,re,subprocess,sys,tarfile,tomllib,zipfile
from pathlib import Path
from release_collect import open_zip
from release_delivery import entries,verify_record,require,sha
from release_relink_delta import source_inventory,native_members
from prepare_external_relink_sources import prepare
import prepare_browser_core_vendor as vendor_recipe
HEAD="56ab39304403829b20e26dfa0ef045be57938f25"
TREE="4230cd3c81fd970819958564a8abdc8b3f312842"
VERSION="0.18.2"
SOURCE_SHA="7283f6dfa226d931becf77ea80d35dcdc9334227cc9b40196fc314745279d7cd"
PINS=json.loads("{\"source\":{\"id\":15590916444,\"run\":46855811171,\"head\":\"9286c30e30ce5cdbd552c5a3eda0a6f6953593dc\",\"attempt\":1,\"name\":\"quprs-v0182-versioned-source-only\",\"sha256\":\"ffcb48244f503fd3c197d41c413be0f9fd7743c27fec361ad50e9a2c25b4f80b\"},\"binding\":{\"id\":15590168348,\"run\":46855811171,\"head\":\"9286c30e30ce5cdbd552c5a3eda0a6f6953593dc\",\"attempt\":1,\"name\":\"quprs-v0182-versioned-binding\",\"sha256\":\"4ba40918b67fd28e183a0a5971a594898348ac3a4aa0f13544913bb5f48f8357\"},\"browser-replay\":{\"id\":15591950568,\"run\":46855811171,\"head\":\"9286c30e30ce5cdbd552c5a3eda0a6f6953593dc\",\"attempt\":1,\"name\":\"quprs-v0182-browser-byte-replay\",\"sha256\":\"40a331b9971634a8a89b9cae40aefaf9746b24a7b36e4cd0c4e9815b265cae2d\"},\"relink\":{\"id\":15591710026,\"run\":46854095265,\"head\":\"e707208198c53bdf05918dffb9939f8a676a8981\",\"attempt\":1,\"name\":\"quprs-v0182-native-relink-witness\",\"sha256\":\"344d6a436e1392a6d85dbf8943c6de7ba607176e868ae5b107caa54c95db0246\"},\"browser\":{\"id\":15587476079,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"tested-browser-site\",\"sha256\":\"67293f47c90e42094c4512ee5032b833ec76091819c70c4b980e8138e4373c26\"},\"core\":{\"id\":15586132609,\"run\":46845990523,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-core\",\"sha256\":\"75d9c6ea0bd9f0f28eba23920741c024244453f1e53f9f15e7f607cb84b1d646\"},\"crate\":{\"id\":15586866468,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"quprs-crate-admission-attempt-1\",\"sha256\":\"1973f89d8392ec96f8643c50ef6e92865aefc21b6a46da0a8db107f4072a585f\"},\"sdist\":{\"id\":15587012861,\"run\":46845999924,\"head\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"attempt\":1,\"name\":\"all-builds-dist-sdist-attempt-1\",\"sha256\":\"d0e79167f322290b7619b01094252f90ad1054d4f01d5377f50bce16d6abde3c\"},\"prior\":{\"id\":15433603035,\"run\":46536569431,\"head\":\"df3bfdd6841c7b43496075b68f4fa4ac671e0996\",\"attempt\":1,\"name\":\"quprs-v0181-final-delivery-candidate\",\"sha256\":\"1110f8860c021b56489a3f7a61de1390b1970fb156343190e188cb9603ce6635\"}}")
WHEELS={"linux-x64":"fd9d92dc2398fac21c2fedb0131452fd5f858911c50f14790e3e34b9c7e36698","linux-arm64":"7c790337351b7db73c11fb9b5aacd2d61402bb723f94cedb834a392c924fac57","macos-intel":"7baa168af9a6b04d3865ea26e670aece0f000c9c7623a95bc3c3e23366643ff7","macos-arm64":"74c25f2b0f7c556c927d18d4fd43ce453998862aad782bc5c49423131757a731"}

def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def encode(x):return (json.dumps(x,sort_keys=True,indent=2)+"\n").encode()
def run(*args,cwd=None):
    return subprocess.check_output(args,cwd=cwd,text=True,timeout=180).strip()
def download(root,keys):
    root.mkdir(parents=True,exist_ok=True)
    runs={}
    for key in keys:
        p=PINS[key]
        if p["run"] not in runs:
            runs[p["run"]]=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(p["run"])))
        r=runs[p["run"]]
        require(r["status"]=="completed" and r["conclusion"]=="success" and r["head_sha"]==p["head"] and r["run_attempt"]==p["attempt"] and r["repository"]["full_name"]==r["head_repository"]["full_name"]=="PhysicsQoo/QuPRS","run "+key)
        a=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/artifacts/"+str(p["id"])))
        require(a["name"]==p["name"] and a["digest"]=="sha256:"+p["sha256"] and not a["expired"] and a["workflow_run"]["id"]==p["run"] and a["workflow_run"]["head_sha"]==p["head"],"artifact "+key)
        with (root/(key+".zip")).open("xb") as f:
            subprocess.run(["gh","api","/repos/PhysicsQoo/QuPRS/actions/artifacts/"+str(p["id"])+"/zip"],stdout=f,check=True,timeout=300)
        require(digest(root/(key+".zip"))==p["sha256"],"download "+key)
def openpin(inp,key):
    p=inp/(key+".zip");require(digest(p)==PINS[key]["sha256"],"ZIP "+key)
    z=open_zip(p);require(z.testzip() is None,"CRC "+key);return z
def graph(project,vendor,edges):
    lock=project/"rust/Cargo.lock";before=digest(lock)
    raw=subprocess.check_output(["cargo","tree","--locked","--offline","--manifest-path",str(project/"rust/Cargo.toml"),"--target","wasm32-unknown-unknown","-p","quprs-web","--edges",edges,"--prefix","none","--format","{p}","--config",'source.crates-io.replace-with="vendored-sources"',"--config",'source.vendored-sources.directory='+json.dumps(str(vendor))],cwd=project,text=True,timeout=120)
    require(digest(lock)==before,"lock mutation")
    pairs=set()
    for line in raw.splitlines():
        m=re.match(r"^([A-Za-z0-9_-]+) v([^ ]+)(?: |$)",line)
        require(m is not None,"unrecognized tree line "+line);pairs.add(m.groups())
    return pairs,raw

def source_replay(inp,out,project):
    require(run("git","rev-parse","HEAD",cwd=project)==HEAD and run("git","rev-parse","HEAD^{tree}",cwd=project)==TREE,"engineering checkout")
    out.mkdir()
    download(inp,["prior","source","browser","core","browser-replay","crate"])
    with openpin(inp,"prior") as z:
        raw=z.read("final-delivery-candidate.json");require(sha(raw)=="76cfb70daef5e33712dbc337864607e00d70100dde7e69065928f8e611699b44","signed historical delivery")
        oldr=json.loads(raw);sitebytes=z.read(oldr["browser"]["name"])
        require(sha(sitebytes)==oldr["browser"]["sha256"],"historical browser")
    with open_zip(io.BytesIO(sitebytes)) as z:oldsite=entries(z)
    require({n:sha(v) for n,v in oldsite.items()}==oldr["browser"]["file_hashes"],"historical site inventory")
    hist=json.loads(oldsite["core-target-notice-review.json"])
    historical_notices=hist.get("notice_payload",hist.get("payload"))
    require(isinstance(historical_notices,dict) and historical_notices,"historical notice receipt")
    with openpin(inp,"source") as z:
        sm=json.loads(z.read("versioned-source-only-manifest.json"));src=out/"quprs-v0.18.2-source-only-candidate.tar.gz";src.write_bytes(z.read(src.name))
    actual,_=source_inventory(src,SOURCE_SHA,TREE)
    require(actual==sm and sm["revision"]==HEAD and len(sm["sources"])==146 and sm["external_exact_identity"]==20,"source manifest")
    with tarfile.open(src,"r:gz") as t:
        native=out/"native.tar.gz";native.write_bytes(t.extractfile("rust/quprs-native-rust-source-candidate.tar.gz").read())
        prior_manifest=json.load(t.extractfile("provenance/v0181-source-only-manifest.json"))
        for n,h in prior_manifest["sources"].items():
            if n.startswith(("external/","gitlinks/","ubuntu/","homebrew/","notices/")):require(sm["sources"][n]==h,"external input "+n)
    require(digest(native)==sm["rust_source_sha256"],"native source")
    reconstructed=prepare(src,out/"external-reconstructed")
    require(len(reconstructed["repos"])==9 and len(reconstructed["gitlinks"])==13,"external reconstruction")
    with openpin(inp,"browser-replay") as z:br=json.loads(z.read("browser-evidence.json"))
    require(br["status"]=="BROWSER_BYTES_REPLAY_VERIFIED_ONLY" and br["revision"]==HEAD and br["tree"]==TREE,"Browser evidence")
    with openpin(inp,"core") as z:
        lock=(project/"rust/Cargo.lock").read_bytes()
        require(z.read("build-evidence/Cargo.lock")==lock,"actual Browser lock")
        core=z.read("web/pkg/quprs_web_bg.wasm")
        cap=json.loads(z.read("build-evidence/browser-core-toolchain.json"))
    with openpin(inp,"browser") as z:
        wasm=z.read("pkg/quprs_web_bg.wasm")
        require(core==wasm and sha(wasm)==br["wasm"]["pkg/quprs_web_bg.wasm"] and json.loads(z.read("build-provenance.json"))["source_sha"]==HEAD,"Browser source and core")
        gpmc="engines/sources/gpmc-mpfr-browser-source.tar.gz"
        def members(data):
            with tarfile.open(fileobj=io.BytesIO(data)) as t:return {m.name:hashlib.file_digest(t.extractfile(m),"sha256").hexdigest() for m in t if m.isfile()}
        require(members(z.read(gpmc))==members(oldsite[gpmc]),"GPMC Browser source drift")
    require(cap["revision"]==HEAD and cap["tree"]==TREE and cap["input_sha256"]["rust/Cargo.lock"]==sha(lock),"Browser actual capture")
    workspace=subprocess.check_output(["git","archive","--format=tar.gz","--prefix=quprs-core-source/",HEAD,"rust","LICENSE.md","NOTICE.md"],cwd=project,timeout=120)
    with tarfile.open(fileobj=io.BytesIO(workspace)) as t:
        for m in t:
            if m.isfile():
                n=m.name.removeprefix("quprs-core-source/")
                require(m.name.startswith("quprs-core-source/") and (project/n).is_file() and digest(project/n)==hashlib.file_digest(t.extractfile(m),"sha256").hexdigest(),"workspace member "+n)
    supplement=out/"browser-lock-source-supplement.zip";supplement.write_bytes(oldsite["engines/sources/quprs-core/browser-lock-source-supplement.zip"])
    require(digest(supplement)==vendor_recipe.SUPPLEMENT,"approved supplement bytes")
    # Recipient helper is changed only in the source and lock pins, then run using those pins.
    recipe_path=Path(vendor_recipe.__file__);rawrecipe=recipe_path.read_text()
    for key,value in (("NATIVE",digest(native)),("LOCK",sha(lock))):
        rawrecipe=re.sub(r'^'+key+r'="[a-f0-9]{64}"$',key+'="'+value+'"',rawrecipe,flags=re.M);setattr(vendor_recipe,key,value)
    vendor=vendor_recipe.assemble(native,supplement,project/"rust/Cargo.lock",out/"vendor-replay")
    version=cap["tools"]["rustc"]["version"]
    ver=re.search(r"^release: ([0-9.]+)$",version,re.M).group(1)
    commit=re.search(r"^commit-hash: ([a-f0-9]{40})$",version,re.M).group(1)
    subprocess.run(["rustup","toolchain","install",ver,"--profile","minimal"],check=True,timeout=300)
    os.environ["RUSTUP_TOOLCHAIN"]=ver
    rustc=run("rustc","-vV");require("commit-hash: "+commit in rustc,"actual Browser compiler pin")
    normal,nt=graph(project,vendor,"normal");allgraph,bt=graph(project,vendor,"normal,build")
    reg={(p["name"],p["version"]):p["checksum"] for p in tomllib.loads(lock.decode())["package"] if p.get("source","").startswith("registry+")}
    histnormal={(p["component"],p["version"]) for p in hist["normal_registry_components"]}
    require(normal & set(reg)==histnormal and normal<=allgraph and len(reg)==277 and len(histnormal)==44,"normal target graph drift")
    histbuild=hist.get("build_only_registry_components",hist.get("build_only_resolution_candidates"))
    require((allgraph-normal)&set(reg)=={(x["name"],x["version"]) for x in histbuild}&set(reg),"build-only target graph drift")
    evidence=out/"evidence";evidence.mkdir();payload={}
    def save(n,b):
        p=evidence/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);payload[n]=sha(b)
    for row in hist["normal_registry_components"]:
        n,v=row["component"],row["version"];require(reg[n,v]==row["registry_checksum"],"registry identity")
        for rel,h in row["notice_candidates"].items():
            k="licenses/quprs-core/registry/"+n+"-"+v+"/"+rel
            b=(vendor/(n+"-"+v)/rel).read_bytes()
            require(sha(b)==h==sha(oldsite[k])==historical_notices[k],"notice "+k);save(k,b)
    sysroot=Path(run("rustc","--print","sysroot"));toolpaths=[n for n in historical_notices if n.startswith("licenses/quprs-core/toolchain/")]
    require(toolpaths and {Path(n).name for n in toolpaths}>={"COPYRIGHT.html","COPYRIGHT-library.html"},"toolchain notice paths")
    for n in toolpaths:save(n,(sysroot/"share/doc/rust"/Path(n).name).read_bytes())
    require(set(payload)==set(historical_notices) and len(payload)==93,"notice inventory")
    with openpin(inp,"crate") as z:
        cr=json.loads(z.read("crate-admission.json"));data=z.read("quprs-0.18.2.crate")
    require(sha(data)==cr["sha256"] and cr["tree"]==TREE and cr["revision"]==HEAD and cr["status"]=="CRATE_ADMISSION_PASS","crate")
    matches={};unknown=[]
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
        ms=[m for m in t.getmembers() if m.isfile()];require(len({m.name for m in ms})==len(ms),"crate inventory")
        for m in ms:
            require(m.name.startswith("quprs-0.18.2/"),"crate path");n=m.name.removeprefix("quprs-0.18.2/");b=t.extractfile(m).read()
            require(not n.startswith(("vendor/","wmc_tools/")) and not n.endswith((".wasm",".so",".dll",".dylib",".exe",".a",".o")) and not b.startswith((b"\x7fELF",b"MZ",b"\x00asm")),"crate binary "+n)
            if n=="Cargo.toml":require(tomllib.loads(b.decode())["package"]["license"]=="MIT","crate license")
            if n.endswith((".rs",".c",".h",".cpp",".hpp",".md")):
                f=project/("LICENSE.md" if n=="LICENSE.md" else "rust/quprs/"+n)
                if f.is_file():require(digest(f)==sha(b),"crate source "+n);matches[n]=sha(b)
                else:unknown.append(n)
    require(not unknown,"unmapped crate source")
    receipt=dict(status="V0182_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS",engineering_tree=TREE,source_revision=HEAD,source_archive_sha256=digest(src),native_source_sha256=digest(native),cargo_lock_sha256=sha(lock),core_wasm_sha256=sha(wasm),workspace_sha256=sha(workspace),registry_packages=len(reg),normal_registry_components=hist["normal_registry_components"],build_only_registry_components=[{"name":n,"version":v} for n,v in sorted((allgraph-normal)&set(reg))],notice_payload=payload,toolchain=rustc,historical_receipt_sha256=sha(oldsite["core-target-notice-review.json"]),external_reconstruction={"repos":len(reconstructed["repos"]),"gitlinks":len(reconstructed["gitlinks"])},crate={"sha256":sha(data),"source_matches":matches,"unmapped_sources":unknown,"file_count":len(ms)},distribution_authorized=False,publication_authorized=False,scope="offline source reconstruction and target resolution; no release builds or fresh external runtime relink")
    (evidence/"offline-source-browser-replay.json").write_bytes(encode(receipt))
    (evidence/"cargo-tree-normal.txt").write_text(nt);(evidence/"cargo-tree-build.txt").write_text(bt)
    (evidence/"prepare_browser_core_vendor.py").write_text(rawrecipe)
    (evidence/"prepare_external_relink_sources.py").write_bytes((Path(__file__).parent/"prepare_external_relink_sources.py").read_bytes())
    (evidence/"quprs-core-workspace.tar.gz").write_bytes(workspace)
    print(receipt["status"],"registry",len(reg),"normal",len(histnormal),"notices",len(payload),"repos",len(reconstructed["repos"]),"gitlinks",len(reconstructed["gitlinks"]),"crate sources",len(matches),flush=True)
def wheel_extract(inp,out,platform):
    download(inp,["binding"])
    with openpin(inp,"binding") as z:
        b=json.loads(z.read("versioned-binding.json"));require(b["tree"]==TREE and b["revision"]==HEAD and not b["errors"],"binding")
        row=next(x for x in b["wheels"] if x["platform"]==platform)
        data=z.read(platform+"/"+row["wheel"]);require(sha(data)==row["staged_wheel_sha256"]==WHEELS[platform],"bound wheel")
    require(native_members(data)==row["native_members"],"native members")
    with open_zip(io.BytesIO(data)) as z:
        e=entries(z);rec,=[n for n in e if n.endswith(".dist-info/RECORD")];verify_record(e,rec)
    out.mkdir();(out/row["wheel"]).write_bytes(data);(out/"binding-row.json").write_bytes(encode(row))
    print("BOUND_WHEEL_SHA_PASS",platform,sha(data),flush=True)
def request(inp,out):
    download(inp,["binding","source","relink","sdist"])
    with openpin(inp,"binding") as z:b=json.loads(z.read("versioned-binding.json"))
    name="quprs-v0.18.2-source-only-candidate.tar.gz"
    with openpin(inp,"source") as z:
        m=json.loads(z.read("versioned-source-only-manifest.json"));source_sha=sha(z.read(name))
    with openpin(inp,"relink") as z:r=json.loads(z.read("relink-witness.json"))
    with openpin(inp,"sdist") as z:
        sdist_name="quprs-0.18.2.tar.gz";sdist=sha(z.read(sdist_name))
    require(source_sha==SOURCE_SHA and sdist==b["sdist_sha256"] and b["tree"]==m["tree"]==r["tree"]==TREE and b["revision"]==m["revision"]==HEAD and r["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and r["source_sha256"]==b["rust_source_sha256"] and r["modified_wheel_distributed"] is False,"source and relink")
    offraw=(inp/"offline/offline-source-browser-replay.json").read_bytes();evidence=json.loads(offraw)
    require(evidence["status"]=="V0182_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS" and evidence["engineering_tree"]==TREE and evidence["source_revision"]==HEAD and evidence["source_archive_sha256"]==source_sha,"offline gate")
    run_id=int(os.environ["GITHUB_RUN_ID"])
    jobs=json.loads(run("gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(run_id)+"/jobs?per_page=100"))["jobs"]
    rows={}
    for x in b["wheels"]:
        platform=x["platform"];j,=[j for j in jobs if j["name"]=="Final bound wheel CP312 ("+platform+")"]
        require(j["conclusion"]=="success","smoke "+platform)
        rr=json.loads((inp/("smoke-"+platform)/"receipt.json").read_text())
        require(rr["platform"]==platform and rr["sha256"]==WHEELS[platform]==x["staged_wheel_sha256"] and rr["status"]=="BOUND_WHEEL_INSTALLED_PASS","smoke receipt")
        rows[x["wheel"]]={"platform":platform,"sha256":rr["sha256"],"original_sha256":x["versioned_wheel"],"smoke_job_id":j["id"]}
    r=dict(schema=1,status="RELEASE_REQUEST_CANDIDATE_ONLY",version=VERSION,revision=HEAD,dev_revision=HEAD,producer_revision=HEAD,engineering_tree=TREE,producer_run=46845999924,final_smoke_run=run_id,source_relink_run=46855811171,native_relink_run=46854095265,inputs={k:{"artifact_id":PINS[k]["id"],"zip_sha256":PINS[k]["sha256"]} for k in ("binding","source","relink","sdist")},wheels=rows,sdist={"name":sdist_name,"sha256":sdist},source_archive={"name":name,"sha256":source_sha},relink_scope="current Linux x64 native MPFR; external relink remains historical pending exact delta review",offline_source_browser_receipt_sha256=sha(offraw),distribution_authorized=False,publication_authorized=False,required_before_publication=["final delivery replay","protected admission seal","public source delivery","explicit owner approval"])
    out.mkdir();p=out/"v0.18.2-release-request-candidate.json";p.write_bytes(encode(r));print("RELEASE_REQUEST_CANDIDATE_ONLY",digest(p),flush=True)
if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="source":source_replay(*(Path(x).resolve() for x in sys.argv[2:5]))
    elif mode=="wheel":wheel_extract(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    elif mode=="request":request(Path(sys.argv[2]),Path(sys.argv[3]))
    else:raise ValueError(mode)
