#!/usr/bin/env python3
"""One immutable RaWMoCS release pin for native and browser. Network only on explicit refresh/stage."""
from pathlib import Path, PurePosixPath
import argparse, hashlib, json, os, re, stat, subprocess, sys, tarfile, tempfile, tomllib, zipfile
from email.parser import BytesParser
ROOT=Path(__file__).resolve().parents[2]
PIN=ROOT/"scripts/web/rawmocs-release.json"
REPO="PhysicsQoo/RaWMoCS"
VERSION=r"\d+\.\d+\.\d+"
SHA=r"[0-9a-f]{64}"
REV=r"[0-9a-f]{40}"
# Version strings below are generated mirrors. The updater replaces only these
# known contexts, then checks every mirror against the single release pin.
MIRRORS={
 "src/QuPRS/utils/solver_adapter.py":[r'RAWMOCS_VERSION = "('+VERSION+r')"'],
 "rust/web/src/lib.rs":[r'report\["solver_version"\] = json!\("('+VERSION+r')"\)'],
 "web/engines/host.js":[r"launch\('rawmocs-v("+VERSION+r")/worker\.js'"],
 "web/worker.js":[r"solver_version!=='("+VERSION+r")'"],
 "web/index.html":[r'RaWMoCS v('+VERSION+r')</option>',r'rawmocs-v('+VERSION+r')/',r'rawmocs-('+VERSION+r')-wasm-source\.zip'],
 "web/app.js":[r"RaWMoCS v("+VERSION+r")'"],
 "web/tests/solver-selector.cjs":[r"solver_version:'("+VERSION+r")'"],
 "web/tests/solver-e2e.cjs":[r"rawmocs_version,'("+VERSION+r")'",r"solver_version,'("+VERSION+r")'",r"rawmocs-v("+VERSION+r")/worker\.js"],
}
def require(ok,reason):
    if not ok: raise ValueError(reason)
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
WHEEL_PLATFORMS = ("manylinux_2_28_x86_64", "manylinux_2_28_aarch64", "macosx_10_12_x86_64", "macosx_11_0_arm64")
def base_names(v):return {f"rawmocs-{v}.crate",f"rawmocs-{v}.tar.gz",f"rawmocs-{v}-wasm.zip",f"rawmocs-{v}-wasm-source.zip","wasm-provenance.json","wasm-review.json","wasm-SHA256SUMS"}
def wheel_names(v):
    if tuple(map(int,v.split("."))) < (0,5,1): return set()
    return {"wheel-distribution.json","wheel-review.json"} | {name for platform in WHEEL_PLATFORMS for name in (f"rawmocs-{v}-cp312-cp312-{platform}.whl",f"rawmocs-{v}-{platform}-wheel-source.tar.gz")}
def names(v):return base_names(v) | wheel_names(v)
def load():
    p=json.loads(PIN.read_text());validate(p);return p
def validate(p):
    v=p["version"]
    require(set(p)=={"version","revision","release_id","assets"} and re.fullmatch(VERSION,v) and re.fullmatch(REV,p["revision"]) and type(p["release_id"]) is int and p["release_id"]>0,"invalid release pin")
    require(set(p["assets"])==names(v),"incomplete asset pin")
    for a in p["assets"].values():
        require(set(a)=={"id","sha256"} and type(a["id"]) is int and a["id"]>0 and re.fullmatch(SHA,a["sha256"]),"invalid asset pin")
def check(p):
    validate(p);v=p["version"]
    manifest=tomllib.loads((ROOT/"rust/quprs/Cargo.toml").read_text())
    dep=manifest["target"]['cfg(not(target_arch = "wasm32"))']["dependencies"]["rawmocs_mpfr"]
    require(dep["package"]=="rawmocs" and dep["version"]=="="+v,"native manifest version mismatch")
    for name in ("rust/Cargo.lock","rust/quprs/Cargo.lock"):
        rows=[r for r in tomllib.loads((ROOT/name).read_text())["package"] if r["name"]=="rawmocs"]
        require(len(rows)==1 and rows[0]["version"]==v and rows[0]["source"]=="registry+https://github.com/rust-lang/crates.io-index" and rows[0]["checksum"]==p["assets"][f"rawmocs-{v}.crate"]["sha256"],name+" version/checksum mismatch")
    for name,patterns in MIRRORS.items():
        content=(ROOT/name).read_text()
        for pattern in patterns:
            hits=re.findall(pattern,content)
            require(hits and set(hits)=={v},name+" generated version mismatch: "+pattern)
    print("RAWMOCS_UNIFIED_PIN_PASS",v,flush=True)
def api(path):return json.loads(subprocess.check_output(["gh","api",path],text=True,timeout=60))
def metadata(version):
    r=api(f"repos/{REPO}/releases/"+("latest" if version=="latest" else f"tags/v{version}"))
    tag=r["tag_name"];v=tag.removeprefix("v")
    require(re.fullmatch(VERSION,v) and tag=="v"+v and (version=="latest" or version==v),"not a stable release")
    require(not r["draft"] and not r["prerelease"] and r["published_at"] and r["author"]["login"]=="github-actions[bot]","not official published release")
    ref=api(f"repos/{REPO}/git/ref/tags/{tag}")["object"]
    for _ in range(4):
        if ref["type"]=="commit":break
        require(ref["type"]=="tag","invalid tag object")
        ref=api(f"repos/{REPO}/git/tags/{ref['sha']}")["object"]
    require(ref["type"]=="commit","unresolved tag")
    a={x["name"]:x for x in r["assets"]};require(len(a)==len(r["assets"]),"duplicate release asset")
    assets={}
    for name in names(v):
        row=a[name];require(row["state"]=="uploaded" and re.fullmatch("sha256:"+SHA,row["digest"]),"unavailable asset "+name)
        assets[name]={"id":row["id"],"sha256":row["digest"][7:]}
    p={"version":v,"revision":ref["sha"],"release_id":r["id"],"assets":assets};validate(p);return p
def verify_downloads(p,d):
    v=p["version"];d.mkdir(parents=True,exist_ok=True)
    args=["gh","release","download","v"+v,"-R",REPO,"--dir",str(d)]
    # Native/browser release validation does not download unrelated platform
    # wheels and their large corresponding-source archives. Their identities
    # are still pinned and checked against official metadata.
    for n in sorted(base_names(v)):args+=["--pattern",n]
    subprocess.run(args,check=True,timeout=240)
    for n in base_names(v):require(digest(d/n)==p["assets"][n]["sha256"],"download digest mismatch "+n)
    with tarfile.open(d/f"rawmocs-{v}.tar.gz","r:gz") as archive:
        rows=archive.getmembers()
        require(len(rows)==len({x.name for x in rows}) and sum(x.size for x in rows)<=512*1024*1024,"invalid Python source archive")
        for x in rows:
            name=PurePosixPath(x.name)
            require(not name.is_absolute() and ".." not in name.parts and (x.isfile() or x.isdir()),"unsafe Python source member")
        info=archive.extractfile(f"rawmocs-{v}/PKG-INFO")
        require(info is not None,"missing Python package metadata")
        meta=BytesParser().parsebytes(info.read())
        require(meta["Name"]=="rawmocs" and meta["Version"]==v,"Python package version mismatch")
    m=json.loads((d/"wasm-provenance.json").read_text())
    require(m["solver"]=="RaWMoCS" and m["status"]=="released" and m["version"]==v and m["revision"]==p["revision"],"release provenance mismatch")
    for name,field in [(f"rawmocs-{v}.crate","crate_sha256"),(f"rawmocs-{v}-wasm.zip","distribution_zip_sha256"),(f"rawmocs-{v}-wasm-source.zip","source_zip_sha256"),("wasm-review.json","review_sha256")]:
        require(m[field]==p["assets"][name]["sha256"],"cross-asset mismatch "+name)
    review=json.loads((d/"wasm-review.json").read_text())
    require(review["status"]=="APPROVED_FOR_REDISTRIBUTION" and review["scope"]=="binary-corresponding-source-licenses" and review["revision"]==p["revision"] and review["version"]==v and review["candidate_digest"]==m["candidate_digest"],"redistribution review mismatch")
    with zipfile.ZipFile(d/f"rawmocs-{v}-wasm.zip") as z:
        rows=z.infolist(); require(len(rows)==len({x.filename for x in rows}) and sum(x.file_size for x in rows)<=512*1024*1024,"invalid archive size or duplicate names")
        for x in rows:
            n=PurePosixPath(x.filename)
            require(not n.is_absolute() and ".." not in n.parts and "\\" not in x.filename and not stat.S_ISLNK(x.external_attr>>16),"unsafe archive member")
        expected={**m["distribution_sha256"],**m["license_sha256"]}
        require(set(m["distribution_sha256"])=={"rawmocs.js","rawmocs.wasm","worker.js"} and {"THIRD-PARTY-NOTICES.txt","REBUILD.md","licenses/rawmocs/LICENSE"}<=set(m["license_sha256"]),"unsupported distribution contract")
        require({x.filename for x in rows if not x.is_dir()}==set(expected),"archive inventory mismatch")
        for n,h in expected.items():require(hashlib.sha256(z.read(n)).hexdigest()==h,"archive member mismatch "+n)
        require(z.read("rawmocs.wasm")[:4]==b"\x00asm","not WASM")
    return m
def wheel_contract(p,manifest,review):
    v=p["version"];revision=p["revision"]
    require(manifest["schema"]==1 and manifest["version"]==v and manifest["revision"]==revision and set(manifest["platforms"])==set(WHEEL_PLATFORMS),"wheel manifest identity mismatch")
    require(review["status"]=="APPROVED_FOR_REDISTRIBUTION" and review["version"]==v and review["revision"]==revision and review["scope"]=="native-wheel-corresponding-source-licenses-relink" and isinstance(review["review_reference"],str) and bool(review["review_reference"].strip()),"wheel review identity mismatch")
    expected={n:p["assets"][n]["sha256"] for n in wheel_names(v)-{"wheel-review.json"}}
    require(review["assets"]==expected,"wheel review asset mismatch")
    for platform,item in manifest["platforms"].items():
        for key,n in (("wheel",f"rawmocs-{v}-cp312-cp312-{platform}.whl"),("source",f"rawmocs-{v}-{platform}-wheel-source.tar.gz")):
            require(item[key]=={"name":n,"sha256":p["assets"][n]["sha256"]},"wheel manifest asset mismatch "+n)

def fetch_wheel(p,d,platform):
    require(platform in WHEEL_PLATFORMS and bool(wheel_names(p["version"])),"unsupported official wheel platform or version")
    v=p["version"];d.mkdir(parents=True,exist_ok=True)
    name=f"rawmocs-{v}-cp312-cp312-{platform}.whl"
    wanted={"wheel-distribution.json","wheel-review.json",name}
    args=["gh","release","download","v"+v,"-R",REPO,"--dir",str(d)]
    for n in sorted(wanted):args+=["--pattern",n]
    subprocess.run(args,check=True,timeout=240)
    for n in wanted:require(digest(d/n)==p["assets"][n]["sha256"],"wheel download digest mismatch "+n)
    wheel_contract(p,json.loads((d/"wheel-distribution.json").read_text()),json.loads((d/"wheel-review.json").read_text()))
    print("RAWMOCS_OFFICIAL_WHEEL_PASS",v,platform,flush=True)

def acquire_cached_wheel(p,d,platform):
    """Runtime reuse of the same pinned official wheel/review contract.
    Version Admission independently checks upstream metadata; cache hits
    never need network access. A miss downloads only the required assets.
    """
    validate(p)
    require(platform in WHEEL_PLATFORMS and bool(wheel_names(p["version"])),
            "unsupported official wheel platform or version")
    v=p["version"];d.mkdir(parents=True,exist_ok=True)
    name=f"rawmocs-{v}-cp312-cp312-{platform}.whl"
    wanted=("wheel-distribution.json","wheel-review.json",name)
    missing=[]
    for n in wanted:
        path=d/n
        if path.is_file() and not path.is_symlink() and digest(path)==p["assets"][n]["sha256"]:
            continue
        if path.exists() or path.is_symlink():
            require(path.is_file() or path.is_symlink(),"unexpected cached wheel object")
            quarantine=Path(tempfile.mkdtemp(prefix="rawmocs-wheel-quarantine-",dir=d.parent))
            path.replace(quarantine/n)
            print("RAWMOCS_WHEEL_CACHE_QUARANTINED",n,flush=True)
        missing.append(n)
    if missing:
        require(metadata(v)==p,"official release identity changed")
        with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
            tmp=Path(tmp)
            args=["gh","release","download","v"+v,"-R",REPO,"--dir",str(tmp)]
            for n in missing:args+=["--pattern",n]
            subprocess.run(args,check=True,timeout=120)
            for n in missing:
                require((tmp/n).is_file() and not (tmp/n).is_symlink() and
                        digest(tmp/n)==p["assets"][n]["sha256"],"wheel download digest mismatch "+n)
            for n in missing:(tmp/n).replace(d/n)
    for n in wanted:
        require((d/n).is_file() and not (d/n).is_symlink() and
                digest(d/n)==p["assets"][n]["sha256"],"wheel cache verification mismatch "+n)
    wheel_contract(p,json.loads((d/"wheel-distribution.json").read_text()),json.loads((d/"wheel-review.json").read_text()))
    if missing:
        marker=os.environ.get("QUPRS_TOOL_CACHE_CHANGED")
        if marker:Path(marker).touch()
    print("RAWMOCS_OFFICIAL_WHEEL_CACHE_"+("RECOVERED" if missing else "HIT"),v,platform,flush=True)
    return d/name


def plan_refresh(version):
    old=load();check(old);p=metadata(version)
    validate(p)
    require(p==old or tuple(map(int,p["version"].split(".")))>tuple(map(int,old["version"].split("."))),"downgrade or changed same-version release refused")
    return {"base":old,"candidate":p}

def apply_refresh(plan,download_dir=None):
    old=load();check(old)
    require(set(plan)=={"base","candidate"} and plan["base"]==old,"stale release update plan")
    p=plan["candidate"];validate(p);v=p["version"]
    if p==old:print("RAWMOCS_ALREADY_CURRENT",v);return
    require(tuple(map(int,v.split(".")))>tuple(map(int,old["version"].split("."))),"downgrade or changed same-version release refused")
    if download_dir is None:
        with tempfile.TemporaryDirectory() as d:verify_downloads(p,Path(d))
    else:
        # Reuse these already verified official assets in this exact admission job.
        verify_downloads(p,Path(download_dir))
    manifest=ROOT/"rust/quprs/Cargo.toml";s=manifest.read_text();needle='version = "='+old["version"]+'"'
    require(s.count(needle)==1,"native manifest anchor");manifest.write_text(s.replace(needle,'version = "='+v+'"'))
    for name,patterns in MIRRORS.items():
        f=ROOT/name;s=f.read_text()
        for pattern in patterns:
            s,n=re.subn(pattern,lambda m:m.group(0)[:m.start(1)-m.start(0)]+v+m.group(0)[m.end(1)-m.start(0):],s)
            require(n>0,"missing version mirror: "+name)
        f.write_text(s)
    subprocess.run(["cargo","update","--manifest-path","rust/Cargo.toml","-p","rawmocs","--precise",v],cwd=ROOT,check=True,timeout=240)
    # A member manifest still resolves the parent workspace lock. Use the
    # existing publication staging tool to resolve the real standalone crate.
    with tempfile.TemporaryDirectory(prefix="quprs-rawmocs-lock-sync-") as d:
        staged=Path(d)/"standalone"
        subprocess.run([sys.executable,str(ROOT/"scripts/stage_rust_crate_candidate.py"),"--output",str(staged)],cwd=ROOT,check=True,timeout=60)
        subprocess.run(["cargo","update","--manifest-path",str(staged/"Cargo.toml"),"-p","rawmocs","--precise",v],cwd=ROOT,check=True,timeout=240)
        (ROOT/"rust/quprs/Cargo.lock").write_bytes((staged/"Cargo.lock").read_bytes())
    check(p)
    PIN.write_text(json.dumps(p,indent=2,sort_keys=True)+"\n")
    print("RAWMOCS_UPDATE_CANDIDATE",v,flush=True)
def refresh(version):
    apply_refresh(plan_refresh(version))

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("command",choices=["check","refresh","fetch","plan","apply-plan","fetch-wheel","acquire-wheel"]);ap.add_argument("argument",nargs="?");ap.add_argument("--plan-file",type=Path);ap.add_argument("--download-dir",type=Path);ap.add_argument("--wheel-platform",choices=WHEEL_PLATFORMS);a=ap.parse_args()
    if a.command=="check":check(load())
    elif a.command in {"refresh","plan"}:
        require(a.argument=="latest" or bool(re.fullmatch(VERSION,a.argument or "")),"specify stable version or latest")
        if a.command=="refresh":
            refresh(a.argument)
        else:
            require(a.plan_file is not None,"plan file required")
            plan=plan_refresh(a.argument)
            a.plan_file.write_text(json.dumps(plan,sort_keys=True)+"\n")
            print("RAWMOCS_REFRESH_PLAN", "UPDATE" if plan["base"]!=plan["candidate"] else "ALREADY_CURRENT")
    elif a.command=="apply-plan":
        require(a.plan_file is not None and a.download_dir is not None,"plan file and download directory required")
        apply_refresh(json.loads(a.plan_file.read_text()),a.download_dir)
    elif a.command=="acquire-wheel":
        p=load();check(p);acquire_cached_wheel(p,Path(a.argument),a.wheel_platform)
    else:
        p=load();check(p);require(metadata(p["version"])==p,"official release identity changed")
        if a.command=="fetch-wheel":
            fetch_wheel(p,Path(a.argument),a.wheel_platform)
        else:
            verify_downloads(p,Path(a.argument));print("RAWMOCS_OFFICIAL_RELEASE_PASS",p["version"])
