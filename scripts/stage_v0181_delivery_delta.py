#!/usr/bin/env python3
"""Review-only v0.18.1 delta: no binary builds, no publication."""
import base64,csv,gzip,hashlib,io,json,os,subprocess,sys,tarfile,tomllib,zipfile
from pathlib import Path,PurePosixPath
TREE="d497cf6da60237b76cf3a1ea95968abe9117a3ce"
HEAD="70ff754214dd7c7709f883e85403dbb9e698c4a0"
DEV="33b049ef7973f7cb316af94ee7f7295e8ee15238"
PRODUCER="448661256dd9fa6e968759da9e34e0d9e4823aaf"
PINS=json.loads('{"prior":[15366646996,"47b9e7ab4b3618462779df4ea2769410dc16d738f373815184a25aea49a7847d"],"prior_source":[15355220368,"d8a9e15ead218fc51239fd69444b88f10128ab34f5ab56948727bc491f8e79a0"],"native":[15391033812,"2362bb6c51304c194dfd48a935410b9b4af32e5fee3acf42ca6058fa8ff7a77a"],"relink":[15396794390,"a48e8cc7f98de543fd0d3f1441bdffef9b73a7d5b3ffde5799a819a1d60bdd70"],"crate":[15397456630,"3d24a6b5a55603510c91307443f3b402a289eff0e8aff312049ef071115cb697"],"browser":[15395353682,"fa35b15012a4070b0c23712b3ffb3a5d243ee9438abbbcb5910f8bf3ed6c11e4"],"linux-x64":[15390909743,"65f648ecabe289e0f66a3ff05ba8562c543014d76f53ec217f6a8f44aad9af33"],"linux-arm64":[15392566345,"46651afa6af774ea8c259c5b99c2a684a4c6dcba96394d9012efc329fbb40053"],"macos-intel":[15391968738,"d32827024de35fff3866257e335a5b9fdb2f073e92860599022d70fd5d869eb6"],"macos-arm64":[15391814876,"7c513eac557507df9c72340331020afe2c543ecb4d272a5615cea5ecc370ed0f"]}')
WHEELS={"linux-x64":"5e3f8fc32d4bf443e366e50668d0f48f5620387276a9bbfae85066ac5753b0f7","linux-arm64":"3871445ff8095d36ee7a949e98eff6950164cf95520c590e1f2c2d312eea30bf","macos-intel":"543962810f378a8b161f054afb24b9b53e5d00ca887f7b1d6c913c9ce951ad24","macos-arm64":"d9560ec366a6d6963e38cb069b2ff094dff5e004705104a7f39e74ea222282aa"}
TOOLS={"1.100.1":"20ddd01716a87c0fcf06ae4752d85a4abc15bcdf","1.100.0":"0ef1bc386059596dada8fb65b50425aab2ea637a","1.98.0":"88d9e12ae178fab0fb5cc050a94da85685d449ea"}
PLATFORM_TOOLS={"linux-x64":"1.100.1","linux-arm64":"1.100.1","macos-intel":"1.98.0","macos-arm64":"1.100.0"}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def encode(x): return (json.dumps(x,sort_keys=True,indent=2)+"\n").encode()
def safe(n):
    p=PurePosixPath(n)
    return bool(p.parts) and not p.is_absolute() and ".." not in p.parts and "\\" not in n
def entries(z):
    names=[n for n in z.namelist() if not n.endswith("/")]
    require(len(names)==len(set(names)) and all(safe(n) for n in names),"unsafe ZIP")
    return {n:z.read(n) for n in names}
def native(e):
    return {n:sha(b) for n,b in e.items() if b[:4]==b"\x7fELF" or b[:4].hex() in {"feedface","feedfacf","cefaedfe","cffaedfe","cafebabe","bebafeca","cafebabf","bfbafeca"}}
def external(e): return {n:h for n,h in native(e).items() if "_pathsum_rust" not in n}
def rh(b): return "sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=")
def check_record(e,rec):
    rows=list(csv.reader(io.StringIO(e[rec].decode())))
    require(len(rows)==len(e) and len({r[0] for r in rows})==len(e),"RECORD inventory")
    for n,h,s in rows:
        require(n in e and ((n==rec and h==s=="") or (n!=rec and h==rh(e[n]) and s==str(len(e[n])))),"RECORD "+n)
def write_wheel(p,e,infos):
    p.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(p,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for n,b in sorted(e.items()):
            if n in infos: z.writestr(infos[n],b,compresslevel=1)
            else:
                i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.create_system=3;i.external_attr=0o100644<<16;i.compress_type=zipfile.ZIP_DEFLATED;z.writestr(i,b,compresslevel=1)
def main():
    inp,out,project=(Path(x).resolve() for x in sys.argv[1:4])
    out.mkdir(parents=True,exist_ok=True)
    for k,(_,h) in PINS.items(): require(digest(inp/(k+".zip"))==h,"input "+k)
    prior=zipfile.ZipFile(inp/"prior.zip");old=json.loads(prior.read("final-delivery-candidate.json"))
    require(sha(prior.read("final-delivery-candidate.json"))=="314687616aafa52e1b3ca7ea94844db1d7faa015dfc93abf6221f54c984090ce","old approved receipt")
    source=zipfile.ZipFile(inp/"native.zip");r=json.loads(source.read("source-candidate.json"));rust=source.read(r["archive"]["name"])
    require(r["tree"]==TREE and r["revision"]==PRODUCER and r["status"]=="RUST_SOURCE_CANDIDATE_ONLY" and sha(rust)==r["archive"]["sha256"],"native source")
    relink=entries(zipfile.ZipFile(inp/"relink.zip"));rr=json.loads(relink["relink-witness.json"])
    require(rr["tree"]==TREE and rr["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and rr["source_sha256"]==sha(rust) and rr["original_wheel_sha256"]==WHEELS["linux-x64"] and rr["modified_wheel_distributed"] is False,"relink")
    for line in relink["SHA256SUMS"].decode().splitlines():
        h,n=line.split(None,1);require(sha(relink[n.strip()])==h,"relink log")
    require(b"QUPRS_RELINK_API_PASS" in relink["original.log"] and b"QUPRS_RELINK_API_PASS" in relink["modified.log"] and b"QUPRS_TEST_ONLY_MPFR_RELINK" not in relink["original.log"] and b"QUPRS_TEST_ONLY_MPFR_RELINK" in relink["modified.log"],"runtime marker")
    for n,b in relink.items(): p=out/"relink"/n;p.parent.mkdir(exist_ok=True);p.write_bytes(b)
    crate=entries(zipfile.ZipFile(inp/"crate.zip"));cr=json.loads(crate["crate-admission.json"])
    require(cr["tree"]==TREE and cr["status"]=="CRATE_ADMISSION_PASS" and sha(crate["quprs-0.18.1.crate"])==cr["sha256"]=="604013cfedf50c23e3629b13e08d2b943c643065043c7691cfa15a979a7847bd","crate")
    old_site=entries(zipfile.ZipFile(io.BytesIO(prior.read(old["browser"]["name"]))))
    require({n:sha(b) for n,b in old_site.items()}==old["browser"]["file_hashes"],"historical browser")
    tool={}
    for ver,commit in TOOLS.items():
        if ver=="1.100.1":
            payload={Path(n).name:b for n,b in old_site.items() if n.startswith("licenses/quprs-core/toolchain/")}
            require({"COPYRIGHT.html","COPYRIGHT-library.html"}<=set(payload),"historical toolchain")
        else:
            subprocess.run(["rustup","toolchain","install",ver,"--profile","minimal"],check=True,timeout=240)
            vv=subprocess.check_output(["rustc","+"+ver,"-vV"],text=True)
            require("commit-hash: "+commit in vv,"toolchain identity")
            sysroot=Path(subprocess.check_output(["rustc","+"+ver,"--print","sysroot"],text=True).strip())
            payload={f.name:f.read_bytes() for f in (sysroot/"share/doc/rust").glob("*") if f.is_file() and ("COPYRIGHT" in f.name or "LICENSE" in f.name)}
            require({"COPYRIGHT.html","COPYRIGHT-library.html"}<=set(payload),"missing toolchain notice "+ver)
        tool[ver]=payload
    binding={"schema":1,"status":"VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY","revision":HEAD,"build_revision":PRODUCER,"dev_revision":DEV,"tree":TREE,"rust_source_sha256":sha(rust),"sdist_sha256":r["sdist"]["sha256"],"historical_source_only_sha256":old["delivery"]["source_sha256"],"historical_final_delivery_zip_sha256":PINS["prior"][1],"distribution_authorized":False,"publication_authorized":False,"errors":[],"wheels":[]}
    for platform,expected in WHEELS.items():
        o=next(v for v in old["wheels"].values() if v["platform"]==platform)
        old_bytes=prior.read("wheels/"+platform+"/"+o["filename"]);require(sha(old_bytes)==o["sha256"],"old wheel")
        before=entries(zipfile.ZipFile(io.BytesIO(old_bytes)))
        with zipfile.ZipFile(inp/(platform+".zip")) as zz:
            name,=[n for n in zz.namelist() if n.endswith(".whl")]; data=zz.read(name)
        require(sha(data)==expected,"new wheel")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            e=entries(z);infos={i.filename:i for i in z.infolist()}
        original=dict(e);a,b=external(before),external(e)
        require(len(a)==len(b)==5 and a==b and native(before)==o["native_members"],"external native drift "+platform)
        meta,=[n for n in e if n.endswith(".dist-info/METADATA")];prefix=meta.removesuffix("METADATA");rec=prefix+"RECORD";check_record(e,rec)
        require(not any(n in e for n in (rec+".jws",rec+".p7s")),"signed wheel")
        nr=json.loads(e[prefix+"quprs-registry-source.json"])
        require(nr["tree"]==TREE and nr["source_archive_sha256"]==sha(rust),"registry binding")
        oldprefix=o["metadata"].removesuffix("METADATA");review=json.loads(before[oldprefix+"quprs-external-source-review.json"])
        require(review["external_exact_identity"]==b and len(review["notice_files"])==70,"historical notice map")
        payload={}
        for n,h in review["notice_files"].items():
            require(n.startswith("third-party/external-candidates/") and safe(n),"unexpected notice path")
            blob=before[oldprefix+"licenses/"+n];require(sha(blob)==h,"historical notice digest");payload[n]=blob
        ver=PLATFORM_TOOLS[platform]
        for n,blob in tool[ver].items(): payload["third-party/rust-toolchain/"+ver+"/"+n]=blob
        header,body=e[meta].split(b"\n\n",1)
        require(b"\nVersion: 0.18.1\n" in header+b"\n","version")
        for n,blob in sorted(payload.items()):
            dest=prefix+"licenses/"+n;require(dest not in e,"notice collision");e[dest]=blob;header+=b"\nLicense-File: "+n.encode()
        e[meta]=header+b"\n\n"+body
        e[prefix+"quprs-external-source-review.json"]=encode({"tree":TREE,"revision":HEAD,"build_revision":PRODUCER,"historical_review":review,"historical_final_wheel_sha256":o["sha256"],"original_wheel_sha256":expected,"rust_source_sha256":sha(rust),"external_exact_identity":b,"notice_files":{n:sha(v) for n,v in payload.items()},"rust_toolchain":{"version":ver,"commit":TOOLS[ver],"scope":"distribution copyright documents; historical platform toolchain byte reproduction not asserted"},"distribution_authorized":False})
        rows=io.StringIO(newline="");writer=csv.writer(rows,lineterminator="\n")
        for n,blob in sorted(e.items()):
            if n!=rec:writer.writerow((n,rh(blob),len(blob)))
        writer.writerow((rec,"",""));e[rec]=rows.getvalue().encode()
        dest=out/"binding"/platform/Path(name).name;write_wheel(dest,e,infos)
        with zipfile.ZipFile(dest) as z:
            actual=entries(z);check_record(actual,rec)
            require(actual==e and native(actual)==native(original) and all(actual[n]==v and z.getinfo(n).external_attr==infos[n].external_attr for n,v in original.items() if n not in (meta,rec)),"wheel replay")
        binding["wheels"].append({"platform":platform,"wheel":dest.name,"versioned_wheel":expected,"staged_wheel_sha256":digest(dest),"external_unchanged":b,"external_changed":{},"native_members":native(original),"notice_count":len(payload),"rust_toolchain":ver})
        print("DELTA_WHEEL_PASS",platform,len(payload),digest(dest),flush=True)
    bind=encode(binding);(out/"binding/versioned-binding.json").write_bytes(bind)
    prev=zipfile.ZipFile(inp/"prior_source.zip");oldmanifest=prev.read("versioned-source-only-manifest.json");m=json.loads(oldmanifest)
    old_source=prev.read("quprs-v0.18.0-source-only-candidate.tar.gz")
    require(sha(old_source)==old["delivery"]["source_sha256"] and len(m["sources"])==134 and m["external_exact_identity"]==20,"prior source")
    removed={"BUILD-INPUTS.md","provenance/rust-receipt.json","provenance/versioned-binding.json","rust/quprs-native-rust-source-candidate.tar.gz"}
    replacement={"BUILD-INPUTS.md":b"# QuPRS v0.18.1 source candidate\n\nExact new native source and locked vendor archive replace v0.18.0 first-party inputs. Historical external source inputs are retained byte-for-byte because all 20 external native members match the previously reviewed final wheels. Historical receipts retain their original identities and limitations. This is review-only, not authorization.\n","provenance/rust-receipt.json":encode(r),"provenance/versioned-binding.json":bind,"provenance/v0180-source-only-manifest.json":oldmanifest,"provenance/v0181-relink-witness.json":relink["relink-witness.json"],"provenance/v0181-crate-admission.json":crate["crate-admission.json"],"rust/quprs-native-rust-source-candidate.tar.gz":rust}
    for v,payload in tool.items():
        for n,blob in payload.items():replacement["toolchain/rust-"+v+"/"+n]=blob
    retained={n:h for n,h in m["sources"].items() if n not in removed}
    require(not set(retained)&set(replacement),"source collision")
    inventory={**retained,**{n:sha(b) for n,b in replacement.items()}}
    manifest={"schema":1,"status":"VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY","tree":TREE,"revision":HEAD,"build_revision":PRODUCER,"historical_source_tree":m["tree"],"historical_source_only_sha256":sha(old_source),"rust_source_sha256":sha(rust),"sources":inventory,"external_exact_identity":20,"staged_wheels":{x["platform"]:x["staged_wheel_sha256"] for x in binding["wheels"]},"toolchains":TOOLS,"distribution_authorized":False,"pending":["final public source guide and recipient route delta replay","owner review","Browser delivery"]};manifest_bytes=encode(manifest)
    (out/"source").mkdir()
    dest=out/"source/quprs-v0.18.1-source-only-candidate.tar.gz"
    def add(t,n,b):
        i=tarfile.TarInfo(n);i.mode=0o644;i.size=len(b);t.addfile(i,io.BytesIO(b))
    with tarfile.open(fileobj=io.BytesIO(old_source),mode="r:gz") as oldtar,dest.open("wb") as f,gzip.GzipFile(fileobj=f,filename="",mtime=0,compresslevel=1) as gz,tarfile.open(fileobj=gz,mode="w|") as newtar:
        members=oldtar.getmembers();require(len(members)==len(m["sources"])+1 and {i.name for i in members}==set(m["sources"])|{"source-only-manifest.json"},"source inventory")
        for i in members:
            require(i.isfile() and safe(i.name),"unsafe tar")
            blob=oldtar.extractfile(i).read()
            if i.name=="source-only-manifest.json":require(blob==oldmanifest,"historical manifest");continue
            require(sha(blob)==m["sources"][i.name],"prior source hash "+i.name)
            if i.name in retained:add(newtar,i.name,blob)
        for n,blob in sorted(replacement.items()):add(newtar,n,blob)
        add(newtar,"source-only-manifest.json",manifest_bytes)
    with tarfile.open(dest) as t:
        members=t.getmembers();require(len(members)==len(inventory)+1 and {i.name for i in members}==set(inventory)|{"source-only-manifest.json"},"new source inventory")
        for n,h in inventory.items():require(hashlib.file_digest(t.extractfile(n),"sha256").hexdigest()==h,"source replay "+n)
        require(t.extractfile("source-only-manifest.json").read()==manifest_bytes,"manifest replay")
    (out/"source/versioned-source-only-manifest.json").write_bytes(manifest_bytes)
    (out/"source/SHA256SUMS").write_text(digest(dest)+"  "+dest.name+"\n")
    # Browser scope: prove which old sources/notices can be reused. Never copy an old core workspace or provenance.
    site=entries(zipfile.ZipFile(inp/"browser.zip"));prov=json.loads(site["build-provenance.json"])
    require(prov["source_sha"]==DEV and site["source-sha.txt"].decode().strip()==DEV,"Browser source")
    wasm={n:sha(b) for n,b in site.items() if n.endswith(".wasm")}
    unchanged={n:h for n,h in wasm.items() if old["browser"]["wasm"].get(n)==h}
    require(len(wasm)==4 and len(unchanged)==3 and set(wasm)-set(unchanged)=={"pkg/quprs_web_bg.wasm"},"Browser delta")
    def tarhash(blob):
        with tarfile.open(fileobj=io.BytesIO(blob)) as t:
            return {m.name:hashlib.file_digest(t.extractfile(m),"sha256").hexdigest() for m in t if m.isfile()}
    name="engines/sources/gpmc-mpfr-browser-source.tar.gz"
    oldg,newg=tarhash(old_site[name]),tarhash(site[name])
    require(oldg==newg and len(newg)==151,"GPMC browser source drift")
    oldws=old_site["engines/sources/quprs-core/quprs-core-workspace.tar.gz"]
    with tarfile.open(fileobj=io.BytesIO(oldws)) as t: oldlock=t.extractfile("quprs-core-source/rust/Cargo.lock").read()
    require(subprocess.check_output(["git","rev-parse","HEAD^{tree}"],cwd=project,text=True).strip()==TREE,"dev workspace")
    lock=(project/"rust/Cargo.lock").read_bytes()
    def registry(blob):
        return sorted((p["name"],p["version"],p["source"],p["checksum"]) for p in tomllib.loads(blob.decode())["package"] if p.get("source","").startswith("registry+"))
    require(registry(oldlock)==registry(lock) and len(registry(lock))==277,"Browser registry drift")
    workspace=subprocess.check_output(["git","archive","--format=tar.gz","--prefix=quprs-core-source/",DEV,"rust","LICENSE.md","NOTICE.md"],cwd=project,timeout=120)
    (out/"browser-delta").mkdir()
    (out/"browser-delta/quprs-core-workspace.tar.gz").write_bytes(workspace)
    (out/"browser-delta/browser-delta.json").write_bytes(encode({"status":"BROWSER_DELTA_CANDIDATE_ONLY","tree":TREE,"source_revision":DEV,"source_sha256":digest(dest),"tested_site_zip_sha256":PINS["browser"][1],"old_site_sha256":old["browser"]["sha256"],"wasm":wasm,"unchanged_wasm":unchanged,"gpmc_source_members_equal":151,"registry_packages_equal":277,"old_lock_sha256":sha(oldlock),"new_lock_sha256":sha(lock),"workspace_sha256":sha(workspace),"pending":["offline vendor replay and actual target graph","final notice/source guide binding and site replay"],"distribution_authorized":False}))
    print("DELTA_SOURCE_PASS",len(retained),len(inventory),digest(dest),"BROWSER_DELTA_PASS",len(unchanged),flush=True)
if __name__=="__main__":main()
