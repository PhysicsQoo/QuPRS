"""W2 official phase transport parity; circuit capture is a separate gate."""
import hashlib,json,os,shutil,subprocess,sys,tarfile,time,zipfile,stat
from pathlib import Path, PurePosixPath
from official_release import PIN, CRATE_SHA
ROOT=Path(__file__).resolve().parent
W,Q=map(lambda x:Path(x).resolve(),sys.argv[1:])
E=W/"evidence";E.mkdir(exist_ok=True)
D=W/"official"
R={"status":"HOLD","scope":"phase-only","quprs":"2a510a7bba0d5af612c84fc2822cc29bcea45daa",
   "provider":PIN,"gpmc_artifact":15258630253,"timings_seconds":{},"circuit_capture":"NOT_RUN"}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(name,args,cwd=None,seconds=240,env=None):
    t=time.monotonic()
    print("W2_STEP_START",name,flush=True)
    try:
        with (E/(name+".log")).open("wb") as f:
            r=subprocess.run(args,cwd=cwd,stdout=f,stderr=subprocess.STDOUT,timeout=seconds,env=env)
        if r.returncode:
            print((E/(name+".log")).read_text(errors="replace")[-6000:])
            raise RuntimeError(name)
    finally:
        R["timings_seconds"][name]=round(time.monotonic()-t,3)
        (E/"phase-receipt.json").write_text(json.dumps(R,indent=2)+"\n")
def main():
    provider=json.loads((E/"official-provider.json").read_text())
    assert provider["status"]=="W2_OFFICIAL_PROVIDER_STAGE_PASS"
    for n,h in provider["manifest"]["distribution_sha256"].items():assert sha(D/n)==h,n
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=Q,text=True).strip()==R["quprs"]
    # Only the QuPRS comparator is reused from prior CI, not a RaWMoCS candidate.
    assert sha(W/"gpmc.zip")=="9c3b6aded7fd0d186ad073128ab900b4eba182261774c0f8afb87b09783c00ec"
    G=W/"gpmc";G.mkdir()
    with zipfile.ZipFile(W/"gpmc.zip") as z:
        rows=z.infolist()
        assert len(rows)==len({x.filename for x in rows})
        assert sum(x.file_size for x in rows)<=512*1024*1024
        for x in rows:
            n=PurePosixPath(x.filename)
            assert not n.is_absolute() and ".." not in n.parts and not stat.S_ISLNK(x.external_attr>>16)
        assert z.testzip() is None
        z.extractall(G)
    manifests=list(G.rglob("PROVENANCE.json"));assert len(manifests)==1
    prov=json.loads(manifests[0].read_text());counter=manifests[0].parent
    assert prov["revision"]=="93cae8dbf2da967e34fea8b7f40bc8f98362e2e0" and prov["emscripten"]=="4.0.23"
    for n,h in prov["sha256"].items():
        p=Path(n);assert not p.is_absolute() and ".." not in p.parts
        assert sha(counter/p)==h,n
    for n in ("gpmc.js","gpmc.wasm","native-gpmc"):
        assert n in prov["sha256"]
        shutil.copy2(counter/n,D/n)
    (D/"native-gpmc").chmod(0o755)
    for n in ("runner.js","output.js"):shutil.copy2(Q/"web/engines"/n,D/n)
    R["gpmc_sha256"]={n:prov["sha256"][n] for n in ("gpmc.js","gpmc.wasm","native-gpmc")}
    # Native comparator from exact official published crate, never a staged alpha.
    archive=W/"rawmocs-0.5.0.crate";assert sha(archive)==CRATE_SHA
    C=W/"native";C.mkdir()
    with tarfile.open(archive,"r:gz") as z:z.extractall(C,filter="data")
    pkg=C/"rawmocs-0.5.0";assert (pkg/"Cargo.lock").is_file()
    target=W/"native-target"
    run("native-rawmocs",["cargo","build","--locked","--release","--bin","rawmocs","-j","2","--target-dir",str(target)],pkg,seconds=600)
    raw=target/"release/rawmocs"
    assert subprocess.check_output([str(raw),"--version"],text=True).strip()=="rawmocs 0.5.0"
    R["native_rawmocs_sha256"]=sha(raw)
    # Build only the phase bridge with the original pinned GMP/MPFR sources.
    prefix=W/"prefix";prefix.mkdir()
    build=W/"phase-build";build.mkdir()
    for name,digest in [("gmp-6.3.0","a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898"),("mpfr-4.2.1","277807353a6726978996945af13e52829e3abd7a9a5b7fb2793894e18f1fcbb2")]:
        archive=counter/"sources"/(name+".tar.xz")
        assert sha(archive)==digest
        with tarfile.open(archive,"r:xz") as z:z.extractall(build,filter="data")
        args=["emconfigure","./configure","--disable-shared","--host=wasm32","--prefix="+str(prefix)]
        args+=["--disable-assembly","--enable-cxx","CFLAGS=-O2","CXXFLAGS=-O2"] if name.startswith("gmp") else ["--with-gmp="+str(prefix),"CFLAGS=-O2 -fPIC"]
        run(name+"-configure",args,build/name,seconds=180)
        run(name+"-make",["emmake","make","-j2"],build/name,seconds=600)
        run(name+"-install",["emmake","make","install"],build/name,seconds=120)
    c=Q/"rust/quprs/native/mpfr_weight_bridge.c";h=Q/"scripts/web"
    R["phase_source_sha256"]={str(p.relative_to(Q)):sha(p) for p in (c,h/"PhaseWeights.hpp")}
    run("phase-native-c",["cc","-O2","-c",str(c),"-o",str(W/"phase-native.o")])
    run("phase-native",["c++","-O2","-I"+str(h),str(ROOT/"bridge.cc"),str(W/"phase-native.o"),"-lmpfr","-lgmpxx","-lgmp","-o",str(W/"phase-native")])
    run("phase-wasm-c",["emcc","-O2","-I"+str(prefix/"include"),"-c",str(c),"-o",str(W/"phase.o")])
    run("phase-wasm",["em++","-O2","-fexceptions","-I"+str(h),"-I"+str(prefix/"include"),str(ROOT/"bridge.cc"),str(W/"phase.o"),"-L"+str(prefix/"lib"),"-lmpfr","-lgmpxx","-lgmp","-sMODULARIZE=1","-sEXPORT_NAME=createPhaseBridge","-sENVIRONMENT=worker","-sEXPORTED_RUNTIME_METHODS=FS,callMain","-sALLOW_MEMORY_GROWTH=1","-sMAXIMUM_MEMORY=67108864","-sINITIAL_MEMORY=33554432","-o",str(D/"phase.js")])
    shutil.copy2(ROOT/"phase-worker.js",D/"phase-worker.js")
    (D/"index.html").write_text("<!doctype html><title>Official W2 phase parity</title>")
    R["bridge_sha256"]={n:sha(D/n) for n in ("phase.js","phase.wasm","phase-worker.js")}
    run("phase-parity",[sys.executable,str(ROOT/"parity.py"),str(D),str(W/"phase-native"),str(D/"native-gpmc"),str(raw),str(E)],seconds=240)
    assert "W2_OFFICIAL_PHASE_PARITY_PASS cases=32 failures=4" in (E/"phase-parity.log").read_text()
    for n in R["bridge_sha256"]:shutil.copy2(D/n,E/n)
    R["status"]="W2_OFFICIAL_PHASE_PARITY_PASS"
try:main()
finally:
    (E/"phase-receipt.json").write_text(json.dumps(R,indent=2)+"\n")
    print("W2_PHASE_RESULT",R["status"],flush=True)
