#!/usr/bin/env python3
"""v0.18.1 recipient delta checks, no builds and no publication."""
import hashlib,io,json,os,re,subprocess,sys,tarfile,tomllib,zipfile
from pathlib import Path
from prepare_browser_core_vendor import assemble
from prepare_external_relink_sources import prepare
TREE="d497cf6da60237b76cf3a1ea95968abe9117a3ce"
DEV="33b049ef7973f7cb316af94ee7f7295e8ee15238"
HEAD="70ff754214dd7c7709f883e85403dbb9e698c4a0"
BUILD="448661256dd9fa6e968759da9e34e0d9e4823aaf"
PINS=json.loads('{"prior":[15366646996,"47b9e7ab4b3618462779df4ea2769410dc16d738f373815184a25aea49a7847d"],"source":[15430755352,"5f93e81f6692a7cc74e1ba8ee9c07509d8b84b47248ee9e147d18042e3b17138"],"delta":[15430276563,"4b69a9c82ef0307bfecff07086b3055c2b5499b452ab4f37dcd9f6733329e6d8"],"browser":[15395353682,"fa35b15012a4070b0c23712b3ffb3a5d243ee9438abbbcb5910f8bf3ed6c11e4"],"core":[15396613380,"489c2c56f8ac462c393e5a9232c82c3a5efe9af03f5b94bfa787f2f1f73c9847"],"crate":[15397456630,"3d24a6b5a55603510c91307443f3b402a289eff0e8aff312049ef071115cb697"],"binding":[15430341476,"120f0c17f4753c9326457f431fd6718eb5551cac3b302706540f51cddf5edeeb"],"relink":[15430805208,"7c30282bfec731f7e56d8a59fa9ad5006616cdfa355329ecf043c8b3243a7a2a"],"sdist":[15390744030,"0e8f1a160090ce667f903c36185e31a0678992cf36b9a76c69a1eaaf2f621fc2"]}')
WHEELS=json.loads('{"linux-x64":"f315e998c99e66a85ad5a25645f5bf7a2cd18a337291b7cb8af66fc52b9bb307","linux-arm64":"d2a93dcb94f967b88ab19b66562b79382aa8cf67bd2e31eb3a1f09edc0b59f2c","macos-intel":"220a8bc19ea33e7274a70598e66b05f247e46a9d9e223bf82059dd60fdef1489","macos-arm64":"0a0d5a1ebeb2eb757f69324a34afe2137d01f6fe9bf1ceb867542430d3bb8c0c"}')
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def encode(x):return (json.dumps(x,sort_keys=True,indent=2)+"\n").encode()
def read(z,n):
    require(z.namelist().count(n)==1,"missing or duplicate "+n)
    return z.read(n)
def openpin(inp,n):
    p=inp/(n+".zip");require(digest(p)==PINS[n][1],"ZIP "+n);return zipfile.ZipFile(p)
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
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=project,text=True).strip()==DEV and subprocess.check_output(["git","rev-parse","HEAD^{tree}"],cwd=project,text=True).strip()==TREE,"checkout")
    old=openpin(inp,"prior");oldr=json.loads(read(old,"final-delivery-candidate.json"))
    oldsite=zipfile.ZipFile(io.BytesIO(read(old,oldr["browser"]["name"])))
    require(sha(read(old,oldr["browser"]["name"]))==oldr["browser"]["sha256"] and {n:sha(oldsite.read(n)) for n in oldsite.namelist()}==oldr["browser"]["file_hashes"],"historical browser")
    hist=json.loads(read(oldsite,"core-target-notice-review.json"))
    source=openpin(inp,"source");sm=json.loads(read(source,"versioned-source-only-manifest.json"))
    src=out/"quprs-v0.18.1-source-only-candidate.tar.gz";src.write_bytes(read(source,src.name))
    require(sm["tree"]==TREE and sm["revision"]==HEAD and len(sm["sources"])==143 and sm["external_exact_identity"]==20 and not sm["distribution_authorized"],"source")
    with tarfile.open(src,"r:gz") as t:
        require({m.name for m in t.getmembers()}==set(sm["sources"])|{"source-only-manifest.json"} and len(t.getmembers())==144,"source member inventory")
        require(json.load(t.extractfile("source-only-manifest.json"))==sm,"source manifest")
        for n,h in sm["sources"].items():require(hashlib.file_digest(t.extractfile(n),"sha256").hexdigest()==h,"source member "+n)
        native=out/"native.tar.gz";native.write_bytes(t.extractfile("rust/quprs-native-rust-source-candidate.tar.gz").read())
        prior_manifest=json.load(t.extractfile("provenance/v0180-source-only-manifest.json"))
        for n,h in prior_manifest["sources"].items():
            if n.startswith(("external/","gitlinks/","ubuntu/","homebrew/","notices/")):require(sm["sources"][n]==h,"retained external input "+n)
    reconstructed=prepare(src,out/"external-reconstructed")
    require(len(reconstructed["repos"])==9 and len(reconstructed["gitlinks"])==13,"external reconstruction")
    delta=openpin(inp,"delta");dr=json.loads(read(delta,"browser-delta.json"))
    require(dr["tree"]==TREE and dr["source_revision"]==DEV and dr["source_sha256"]==digest(src),"delta source")
    workspace=read(delta,"quprs-core-workspace.tar.gz");require(sha(workspace)==dr["workspace_sha256"],"workspace")
    with tarfile.open(fileobj=io.BytesIO(workspace),mode="r:gz") as t:
        names=[m.name for m in t.getmembers()];require(len(names)==len(set(names)),"workspace duplicate")
        for m in t:
            if m.isfile():
                n=m.name.removeprefix("quprs-core-source/")
                require(m.name.startswith("quprs-core-source/") and (project/n).is_file() and digest(project/n)==hashlib.file_digest(t.extractfile(m),"sha256").hexdigest(),"workspace member "+n)
        lock=(project/"rust/Cargo.lock").read_bytes()
        require(t.extractfile("quprs-core-source/rust/Cargo.lock").read()==lock,"workspace lock")
    core=openpin(inp,"core");require(read(core,"build-evidence/Cargo.lock")==lock,"actual browser build lock")
    browser=openpin(inp,"browser")
    wasm=read(browser,"pkg/quprs_web_bg.wasm")
    require(read(core,"web/pkg/quprs_web_bg.wasm")==wasm and sha(wasm)==dr["wasm"]["pkg/quprs_web_bg.wasm"],"actual core")
    require(json.loads(read(browser,"build-provenance.json"))["source_sha"]==DEV,"browser source")
    supplement=out/"browser-lock-source-supplement.zip";supplement.write_bytes(read(oldsite,"engines/sources/quprs-core/browser-lock-source-supplement.zip"))
    vendor=assemble(native,supplement,project/"rust/Cargo.lock",out/"vendor-replay")
    rustc=subprocess.check_output(["rustc","-vV"],text=True);require("commit-hash: 20ddd01716a87c0fcf06ae4752d85a4abc15bcdf" in rustc,"rustc")
    normal,nt=graph(project,vendor,"normal");allgraph,bt=graph(project,vendor,"normal,build")
    reg={(p["name"],p["version"]):p["checksum"] for p in tomllib.loads(lock.decode())["package"] if p.get("source","").startswith("registry+")}
    histnormal={(p["component"],p["version"]) for p in hist["normal_registry_components"]}
    require(len(reg)==277 and normal & set(reg)==histnormal and len(histnormal)==44 and normal<=allgraph,"normal target delta")
    require((allgraph-normal)&set(reg)=={(x["name"],x["version"]) for x in hist["build_only_resolution_candidates"]}&set(reg),"build-only target delta")
    for row in hist["normal_registry_components"]:
        n,v=row["component"],row["version"];require(reg[n,v]==row["registry_checksum"],"registry")
        for rel,h in row["notice_candidates"].items():
            k="licenses/quprs-core/registry/"+n+"-"+v+"/"+rel
            require(digest(vendor/(n+"-"+v)/rel)==h==sha(read(oldsite,k))==hist["payload"][k],"notice "+k)
    sysroot=Path(subprocess.check_output(["rustc","--print","sysroot"],text=True).strip())
    for n,h in hist["toolchain_notice_candidates"].items():require(digest(sysroot/"share/doc/rust"/Path(n).name)==h==sha(read(oldsite,n)),"runtime notice "+n)
    require(len(hist["payload"])==93 and not hist["missing_notice_candidates"],"notice inventory")
    c=openpin(inp,"crate");cr=json.loads(read(c,"crate-admission.json"));data=read(c,"quprs-0.18.1.crate")
    require(sha(data)==cr["sha256"]=="604013cfedf50c23e3629b13e08d2b943c643065043c7691cfa15a979a7847bd" and cr["tree"]==TREE,"crate")
    matches={};unknown=[]
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
        members=[m for m in t.getmembers() if m.isfile()]
        require(len({m.name for m in members})==len(members),"crate duplicate")
        for m in members:
            require(m.name.startswith("quprs-0.18.1/"),"crate path");n=m.name.removeprefix("quprs-0.18.1/");b=t.extractfile(m).read()
            require(not n.startswith(("vendor/","wmc_tools/")) and not n.endswith((".wasm",".so",".dll",".dylib",".exe",".a",".o")) and not b.startswith((b"\x7fELF",b"MZ",b"\x00asm")),"crate binary "+n)
            if n=="Cargo.toml":require(tomllib.loads(b.decode())["package"]["license"]=="MIT","crate license")
            if n.endswith((".rs",".c",".h",".cpp",".hpp",".md")):
                f=project/("LICENSE.md" if n=="LICENSE.md" else "rust/quprs/"+n)
                if f.is_file():require(digest(f)==sha(b),"crate source "+n);matches[n]=sha(b)
                else:unknown.append(n)
    evidence=out/"evidence";evidence.mkdir()
    receipt={"status":"V0181_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS","engineering_tree":TREE,"source_revision":DEV,"source_archive_sha256":digest(src),"native_source_sha256":digest(native),"cargo_lock_sha256":sha(lock),"core_wasm_sha256":sha(wasm),"registry_packages":277,"normal_registry_components":hist["normal_registry_components"],"build_only_registry_components":[{"name":n,"version":v} for n,v in sorted((allgraph-normal)&set(reg))],"notice_payload":hist["payload"],"toolchain":rustc,"historical_receipt_sha256":sha(read(oldsite,"core-target-notice-review.json")),"external_reconstruction":{"repos":len(reconstructed["repos"]),"gitlinks":len(reconstructed["gitlinks"])},"crate":{"sha256":sha(data),"source_matches":matches,"unmapped_sources":unknown,"file_count":len(members)},"distribution_authorized":False,"publication_authorized":False,"scope":"offline Cargo resolution and source reconstruction only; no WASM or external solver compilation; historic runtime relink witness remains historic"}
    (evidence/"offline-source-browser-replay.json").write_bytes(encode(receipt))
    (evidence/"cargo-tree-normal.txt").write_text(nt);(evidence/"cargo-tree-build.txt").write_text(bt)
    for n,h in hist["payload"].items():
        p=evidence/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(read(oldsite,n))
    for n in ("prepare_browser_core_vendor.py","prepare_external_relink_sources.py"):(evidence/n).write_bytes((Path(__file__).parent/n).read_bytes())
    print(receipt["status"],"registry",277,"normal",44,"notices",93,"repos",9,"gitlinks",13,"crate_sources",len(matches),"unmapped",unknown,flush=True)
def wheel_extract(inp,out,platform):
    z=openpin(inp,"binding");b=json.loads(read(z,"versioned-binding.json"))
    require(b["tree"]==TREE and not b["errors"],"binding")
    row=next(x for x in b["wheels"] if x["platform"]==platform)
    data=read(z,platform+"/"+row["wheel"]);require(sha(data)==row["staged_wheel_sha256"]==WHEELS[platform],"wheel")
    out.mkdir(parents=True,exist_ok=True);(out/row["wheel"]).write_bytes(data)
    (out/"binding-row.json").write_bytes(encode(row))
    print("BOUND_WHEEL_SHA_PASS",platform,sha(data))
def request(inp,out):
    import os
    b=json.loads(read(openpin(inp,"binding"),"versioned-binding.json"))
    s=openpin(inp,"source");m=json.loads(read(s,"versioned-source-only-manifest.json"))
    r=json.loads(read(openpin(inp,"relink"),"relink-witness.json"))
    sz=openpin(inp,"sdist");name,=[n for n in sz.namelist() if n.endswith(".tar.gz")]
    sdist=sha(read(sz,name));require(sdist==b["sdist_sha256"],"sdist")
    source_name="quprs-v0.18.1-source-only-candidate.tar.gz";source_sha=sha(read(s,source_name))
    require(b["tree"]==m["tree"]==r["tree"]==TREE and r["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and r["source_sha256"]==b["rust_source_sha256"] and r["modified_wheel_distributed"] is False,"source/relink")
    evidence=json.loads((inp/"offline/offline-source-browser-replay.json").read_text())
    require(evidence["status"]=="V0181_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS" and evidence["source_archive_sha256"]==source_sha,"offline gate")
    run=int(os.environ["GITHUB_RUN_ID"])
    jobs=json.loads(subprocess.check_output(["gh","api","/repos/PhysicsQoo/QuPRS/actions/runs/"+str(run)+"/jobs?per_page=100"],text=True))["jobs"]
    rows={}
    for x in b["wheels"]:
        p=x["platform"];j,=[j for j in jobs if j["name"]=="Final bound wheel CP312 ("+p+")"]
        require(j["conclusion"]=="success","smoke "+p)
        rr=json.loads((inp/("smoke-"+p)/"receipt.json").read_text())
        require(rr["platform"]==p and rr["sha256"]==WHEELS[p] and rr["status"]=="BOUND_WHEEL_INSTALLED_PASS","smoke receipt")
        rows[x["wheel"]]={"platform":p,"sha256":WHEELS[p],"smoke_job_id":j["id"]}
    request={"schema":1,"status":"RELEASE_REQUEST_CANDIDATE_ONLY","version":"0.18.1","revision":HEAD,"dev_revision":DEV,"producer_revision":BUILD,"engineering_tree":TREE,"producer_run":46445850679,"final_smoke_run":run,"source_relink_run":46526744608,"inputs":{k:{"artifact_id":PINS[k][0],"zip_sha256":PINS[k][1]} for k in ("binding","source","relink","sdist")},"wheels":rows,"sdist":{"name":name,"sha256":sdist},"source_archive":{"name":source_name,"sha256":source_sha},"relink_scope":"current Linux x64 CP312 vendored MPFR; historical external solver relink evidence requires explicit byte-identity delta review","offline_source_browser_receipt_sha256":sha((inp/"offline/offline-source-browser-replay.json").read_bytes()),"distribution_authorized":False,"publication_authorized":False,"required_before_publication":["final delivery replay and historical witness binding","public source delivery","explicit owner approval"]}
    out.mkdir(parents=True,exist_ok=True);p=out/"v0.18.1-release-request-candidate.json";p.write_bytes(encode(request));print("RELEASE_REQUEST_CANDIDATE_ONLY",digest(p))
if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="source":source_replay(*(Path(x).resolve() for x in sys.argv[2:5]))
    elif mode=="wheel":wheel_extract(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    elif mode=="request":request(Path(sys.argv[2]),Path(sys.argv[3]))
    else:raise ValueError(mode)
