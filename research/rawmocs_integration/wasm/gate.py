"""W2 official circuit replay using admitted descriptor bridge."""
import hashlib,json,os,shutil,subprocess,sys,tarfile,time,zipfile,stat
from pathlib import Path, PurePosixPath
from official_release import PIN, CRATE_SHA
ROOT=Path(__file__).resolve().parent
W,Q=map(lambda x:Path(x).resolve(),sys.argv[1:])
E=W/"evidence";E.mkdir(exist_ok=True)
D=W/"official"
R={"status":"HOLD","scope":"circuit-replay","quprs":"2a510a7bba0d5af612c84fc2822cc29bcea45daa",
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
        (E/"circuit-receipt.json").write_text(json.dumps(R,indent=2)+"\n")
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
    # Reuse the exact admitted W2 descriptor-level bridge, not a new WASM build.
    phase_zip=W/"phase-evidence.zip"
    assert sha(phase_zip)=="684652099c30e0d9d28e0149546fdf27d42f5f8a426ef9e2800dafc97f6c8ee8"
    P=W/"phase-admitted";P.mkdir()
    with zipfile.ZipFile(phase_zip) as z:
        assert len(z.namelist())==len(set(z.namelist()))
        assert sum(x.file_size for x in z.infolist())<=128*1024*1024
        for x in z.infolist():
            n=PurePosixPath(x.filename)
            assert not n.is_absolute() and ".." not in n.parts and not stat.S_ISLNK(x.external_attr>>16)
        assert z.testzip() is None
        z.extractall(P)
    prior=json.loads((P/"phase-receipt.json").read_text())
    assert prior["status"]=="W2_OFFICIAL_PHASE_PARITY_PASS" and prior["quprs"]==R["quprs"] and prior["provider"]==PIN
    assert prior["gpmc_sha256"]==R["gpmc_sha256"]
    c=Q/"rust/quprs/native/mpfr_weight_bridge.c";h=Q/"scripts/web"
    for n,digest in prior["phase_source_sha256"].items():assert sha(Q/n)==digest,n
    assert set(prior["bridge_sha256"])=={"phase.js","phase.wasm","phase-worker.js"}
    for n,digest in prior["bridge_sha256"].items():
        assert sha(P/n)==digest,n
        shutil.copy2(P/n,D/n)
    assert sha(ROOT/"phase-worker.js")==prior["bridge_sha256"]["phase-worker.js"]
    R["bridge_sha256"]=prior["bridge_sha256"]
    R["phase_artifact"]=15301755831
    run("phase-native-c",["cc","-O2","-c",str(c),"-o",str(W/"phase-native.o")])
    run("phase-native",["c++","-O2","-I"+str(h),str(ROOT/"bridge.cc"),str(W/"phase-native.o"),"-lmpfr","-lgmpxx","-lgmp","-o",str(W/"phase-native")])
    # Deterministic traversal experiment, scoped to browser-transport builds.
    # The exact failed HH evidence showed a 2<->3 unweighted-variable permutation.
    # Do not change the replay equality rule, source phases or native production path.
    wmc=Q/"rust/quprs/src/wmc.rs"
    before=wmc.read_text()
    R["original_encoder_sha256"]=sha(wmc)
    phase_old="        for (mono, coeff) in &ps.p.terms {"
    phase_new="""        // Canonical monomial traversal for cross-target browser capture/replay.
        // FxHash bucket order is not a stable cross-architecture contract.
        #[cfg(feature="browser-transport")]
        let ordered_terms = if crate::browser_transport::active() {
            let mut terms: Vec<_> = ps.p.terms.iter().collect();
            terms.sort_unstable_by(|(a, _), (b, _)| a.cmp(b));
            Some(terms)
        } else {
            None
        };
        #[cfg(feature="browser-transport")]
        let terms = ordered_terms.iter().flatten().copied()
            .chain(ps.p.terms.iter().filter(|_| ordered_terms.is_none()));
        #[cfg(not(feature="browser-transport"))]
        let terms = &ps.p.terms;
        for (mono, coeff) in terms {"""
    anf_old="            let anf_vec: Vec<Monomial> = ps.f.functions[i].iter().cloned().collect();"
    anf_new="""            #[allow(unused_mut)]
            let mut anf_vec: Vec<Monomial> = ps.f.functions[i].iter().cloned().collect();
            #[cfg(feature="browser-transport")]
            if crate::browser_transport::active() {
                anf_vec.sort_unstable();
            }"""
    assert before.count(phase_old)==1 and before.count(anf_old)==1
    wmc.write_text(before.replace(phase_old,phase_new).replace(anf_old,anf_new))
    R["staged_encoder_sha256"]=sha(wmc)
    patch=subprocess.check_output(["git","diff","--","rust/quprs/src/wmc.rs"],cwd=Q,text=True)
    assert patch
    (E/"encoder-determinism.patch").write_text(patch)
    # Stage only the existing adapter in the pinned QuPRS core; never alter the production source.
    lib=Q/"rust/web/src/lib.rs"
    R["original_browser_adapter_sha256"]=sha(lib)
    lib.write_text(lib.read_text()+"\n"+(ROOT/"adapter.rs").read_text())
    example=Q/"rust/web/examples/w2b_check.rs";example.parent.mkdir(exist_ok=True)
    shutil.copy2(ROOT/"native.rs",example)
    R["staged_adapter_sha256"]=sha(lib)
    env=dict(os.environ,QUPRS_WEB_SOURCE_REVISION=R["quprs"])
    run("quprs-native-test",["cargo","test","--locked","--manifest-path","rust/Cargo.toml","-p","quprs-web"],Q,seconds=420,env=env)
    run("quprs-native-example",["cargo","build","--locked","--manifest-path","rust/Cargo.toml","-p","quprs-web","--release","--example","w2b_check"],Q,seconds=420,env=env)
    bindgen=shutil.which("wasm-bindgen")
    if not bindgen:
        run("bindgen",["cargo","install","wasm-bindgen-cli","--locked","--version","0.2.100"],seconds=600)
    assert subprocess.check_output(["wasm-bindgen","--version"],text=True).strip()=="wasm-bindgen 0.2.100"
    run("quprs-wasm",["cargo","build","--locked","--manifest-path","rust/Cargo.toml","--release","--target","wasm32-unknown-unknown","-p","quprs-web"],Q,seconds=420,env=dict(env,RUSTFLAGS="-C link-arg=--max-memory=536870912"))
    run("bindgen-web",["wasm-bindgen",str(Q/"rust/target/wasm32-unknown-unknown/release/quprs_web.wasm"),"--target","web","--out-dir",str(D)],seconds=90)
    (D/"index.html").write_text("<!doctype html><title>W2 official circuit replay</title>")
    run("circuit-replay",[sys.executable,str(ROOT/"replay.py"),str(D),str(Q/"rust/target/release/examples/w2b_check"),str(D/"native-gpmc"),str(raw),str(W/"phase-native"),str(E)],seconds=240)
    assert "W2_OFFICIAL_CIRCUIT_REPLAY_PASS" in (E/"circuit-replay.log").read_text()
    R["status"]="W2_OFFICIAL_CIRCUIT_REPLAY_PASS";R["circuit_capture"]="PASS"
try:main()
finally:
    (E/"circuit-receipt.json").write_text(json.dumps(R,indent=2)+"\n")
    print("W2_CIRCUIT_RESULT",R["status"],flush=True)
