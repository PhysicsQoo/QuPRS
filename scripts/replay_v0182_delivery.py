#!/usr/bin/env python3
"""v0.18.2 offline recipient source, notice and install replay; no release builds."""
import hashlib,io,json,os,re,subprocess,sys,tarfile,tomllib,zipfile
from pathlib import Path
open_zip=zipfile.ZipFile
from release_delivery import entries,verify_record,require,sha
from release_relink_delta import source_inventory,native_members
from prepare_external_relink_sources import prepare
import prepare_browser_core_vendor as vendor_recipe
HEAD="c1ade7c0862bb5f6ab041083e0dfd970362701b1"
TREE="ad8aa5c7ad7f309782b94486edb78aa51f58a193"
VERSION="0.18.2"
SOURCE_SHA="801983682aeb653989719fc6426f17d2523e62bd60e747f667113a1e2991f5d2"
PINS={"source":{"id":15626026547,"run":46918581632,"head":"284f8b3adb3d9bb8b312dc248460580db1ac02a1","attempt":1,"name":"quprs-v0182-versioned-source-only","sha256":"579dfff28803f50ce08a2332bd7b10f61540f2903c533d3fe237441ebd1724e5"},"binding":{"id":15626181269,"run":46918581632,"head":"284f8b3adb3d9bb8b312dc248460580db1ac02a1","attempt":1,"name":"quprs-v0182-versioned-binding","sha256":"9506b3b65a710d0ebacd53baaeec0695a0ab612d6dbfd9098704811b57813a45"},"browser-replay":{"id":15625072101,"run":46918581632,"head":"284f8b3adb3d9bb8b312dc248460580db1ac02a1","attempt":1,"name":"quprs-v0182-browser-byte-replay","sha256":"799464a3b9de5d9f163bc43f6520183215d84f663af0448bf122a52c826047f7"},"relink":{"id":15622799417,"run":46915527966,"head":"eac44ae0841e9b7308aab89910c5080d70c89290","attempt":1,"name":"quprs-v0182-native-relink-witness","sha256":"bb77bb0c6f628bb8e54a2b188bc471b485d52854c631ee7fe03b7fdf96b35013"},"browser":{"id":15607516434,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"tested-browser-site","sha256":"4842b62cefded6fd31f219eed2993928d472c42800f4f15719d8806d6b042b9c"},"crate":{"id":15624318882,"run":46915527966,"head":"eac44ae0841e9b7308aab89910c5080d70c89290","attempt":1,"name":"quprs-v0182-crate-admission","sha256":"580e681b0ceec1dc48c1cb05ab922e5c4cba15ea5495f8c70fa0c3cb455581b6"},"sdist":{"id":15608730601,"run":46886181236,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":5,"name":"all-builds-dist-sdist","sha256":"25784093e223230b80fe3ee3cc870b2c37c8a0f932018cd9f8aab494a8980e07"},"prior":{"id":15433603035,"run":46536569431,"head":"df3bfdd6841c7b43496075b68f4fa4ac671e0996","attempt":1,"name":"quprs-v0181-final-delivery-candidate","sha256":"1110f8860c021b56489a3f7a61de1390b1970fb156343190e188cb9603ce6635"},"core":{"id":15607425423,"run":46886166745,"head":"c1ade7c0862bb5f6ab041083e0dfd970362701b1","attempt":2,"name":"quprs-core","sha256":"e5b484e042c47e31fdf0bb6e41fef650fdbe806a23d2f406477297c8da1aa5ba"}}
WHEELS={"linux-x64":"0d9a538ab8cb3b2f420593d9fa81dc787418d263f5a210d8b5f30f45c26d8eb0","linux-arm64":"883ee0171aceb3c69ead4a97744add0873b5a24e27c72c8d025b5ce6a8e48d04","macos-intel":"6661aed27515632a79ce6896fa09e7bfaf0d91aacd089fc3fdb715726dc89ab9","macos-arm64":"eda231aa7136d7e8e9065b33b33c12f52d97660edd3577b646eb1f500b61cf36"}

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
    download(inp,["prior","source","browser","core","browser-replay","crate","relink"])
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
    with openpin(inp,"browser") as z:
        wasm=z.read("pkg/quprs_web_bg.wasm")
        require(core==wasm and sha(wasm)==br["wasm"]["pkg/quprs_web_bg.wasm"] and json.loads(z.read("build-provenance.json"))["source_sha"]==HEAD,"Browser source and core")
        gpmc="engines/sources/gpmc-mpfr-browser-source.tar.gz"
        def members(data):
            with tarfile.open(fileobj=io.BytesIO(data)) as t:return {m.name:hashlib.file_digest(t.extractfile(m),"sha256").hexdigest() for m in t if m.isfile()}
        require(members(z.read(gpmc))==members(oldsite[gpmc]),"GPMC Browser source drift")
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
    # Exact compiler identity read from original successful Browser core job 143477915662.
    ver="1.100.1"
    commit="20ddd01716a87c0fcf06ae4752d85a4abc15bcdf"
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
    # Preserve byte-identical source and relink members together for the restored publisher's same-run mapping.
    for label in ("source","relink"):
        with openpin(inp,label) as z:
            files=entries(z);target=out/("retained-"+label);target.mkdir()
            for name,blob in files.items():
                require("/" not in name,"unexpected retained member")
                (target/name).write_bytes(blob)
            require(entries(z)=={p.name:p.read_bytes() for p in target.iterdir()},"retained member mismatch")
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
if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="source":source_replay(*(Path(x).resolve() for x in sys.argv[2:5]))
    elif mode=="wheel":wheel_extract(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:raise ValueError(mode)
