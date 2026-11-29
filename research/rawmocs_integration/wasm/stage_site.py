"""Assemble the W4 experimental site from admitted release assets, never rebuild a solver."""
import hashlib,json,shutil,subprocess,sys,zipfile,stat
from pathlib import Path,PurePosixPath
from official_release import PIN,ASSETS
W,core,site=map(lambda x:Path(x).resolve(),sys.argv[1:])
E=W/"evidence";E.mkdir(exist_ok=True)
R={"status":"HOLD","scope":"experimental-site","source":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def unpack(p,d,expected):
    assert sha(p)==expected,p
    d.mkdir()
    with zipfile.ZipFile(p) as z:
        rows=z.infolist()
        assert len(rows)==len({x.filename for x in rows})
        assert sum(x.file_size for x in rows)<=512*1024*1024
        for x in rows:
            n=PurePosixPath(x.filename)
            assert not n.is_absolute() and ".." not in n.parts and not stat.S_ISLNK(x.external_attr>>16)
        assert z.testzip() is None
        z.extractall(d)
def main():
    official=W/"official"; downloads=W/"downloads"
    receipt=json.loads((E/"official-provider.json").read_text())
    assert receipt["status"]=="W2_OFFICIAL_PROVIDER_STAGE_PASS"
    manifest=receipt["manifest"]
    for n,h in manifest["distribution_sha256"].items():assert sha(official/n)==h,n
    counter=W/"counter"
    unpack(W/"gpmc.zip",counter,"9c3b6aded7fd0d186ad073128ab900b4eba182261774c0f8afb87b09783c00ec")
    dirs=list(counter.rglob("PROVENANCE.json"));assert len(dirs)==1
    G=dirs[0].parent
    original=json.loads(dirs[0].read_text())
    assert original["revision"]=="93cae8dbf2da967e34fea8b7f40bc8f98362e2e0"
    phase=W/"phase"
    unpack(W/"phase-evidence.zip",phase,"684652099c30e0d9d28e0149546fdf27d42f5f8a426ef9e2800dafc97f6c8ee8")
    prior=json.loads((phase/"phase-receipt.json").read_text())
    assert prior["status"]=="W2_OFFICIAL_PHASE_PARITY_PASS" and prior["provider"]==PIN
    assert prior["gpmc_sha256"]=={n:original["sha256"][n] for n in ("gpmc.js","gpmc.wasm","native-gpmc")}
    # The exact original source-phase implementation must still match the admitted bridge.
    for n,h in prior["phase_source_sha256"].items():assert sha(Path(n))==h,n
    subprocess.run([sys.executable,"scripts/web/assemble.py",str(core),str(G),str(site)],check=True)
    engines=site/"engines"
    raw=engines/"rawmocs-v0.5.0"
    shutil.copytree(official,raw)
    # Preserve the original distribution and exact corresponding source/notice assets.
    for n,(_,digest) in ASSETS.items():
        assert sha(downloads/n)==digest,n
        shutil.copy2(downloads/n,raw/n)
    assert set(prior["bridge_sha256"])=={"phase.js","phase.wasm","phase-worker.js"}
    for n,h in prior["bridge_sha256"].items():
        assert sha(phase/n)==h,n
        shutil.copy2(phase/n,engines/n)
    # Publish bridge source alongside the GPMC GNU source bundle.
    bridge_src=engines/"sources"/"quprs-phase-bridge"
    bridge_src.mkdir()
    for n in ("research/rawmocs_integration/wasm/bridge.cc","research/rawmocs_integration/wasm/phase-worker.js","scripts/web/PhaseWeights.hpp","rust/quprs/native/mpfr_weight_bridge.c"):
        shutil.copy2(n,bridge_src/Path(n).name)
    assert sha(bridge_src/"phase-worker.js")==prior["bridge_sha256"]["phase-worker.js"]
    assert sha(bridge_src/"PhaseWeights.hpp")==prior["phase_source_sha256"]["scripts/web/PhaseWeights.hpp"]
    assert sha(bridge_src/"mpfr_weight_bridge.c")==prior["phase_source_sha256"]["rust/quprs/native/mpfr_weight_bridge.c"]
    # Pin the bridge recipe to the exact historical build source, rather than
    # claiming the current gate (which no longer builds the bridge) produced it.
    (bridge_src/"REBUILD.txt").write_text("Admitted phase bridge build: https://github.com/PhysicsQoo/QuPRS/actions/runs/46239273621\nRecipe: https://github.com/PhysicsQoo/QuPRS/blob/6898b833195620a082c468fa736450d127c2a872/research/rawmocs_integration/wasm/gate.py\nGNU source archives: ../gpmc-mpfr-browser-source.tar.gz\n")
    (site/"source-sha.txt").write_text(R["source"]+"\n")
    companion={"version":PIN["version"],"revision":PIN["revision"],"release_id":PIN["release_id"],
      "distribution_zip_sha256":PIN["distribution_zip_sha256"],"provenance_sha256":PIN["provenance_sha256"],
      "files":{str(p.relative_to(engines)):sha(p) for p in raw.rglob("*") if p.is_file()},
      "phase_sha256":prior["bridge_sha256"],
      "phase_source_sha256":{str(p.relative_to(engines)):sha(p) for p in bridge_src.iterdir()}}
    (engines/"RAWMOCS_PROVENANCE.json").write_text(json.dumps(companion,indent=2)+"\n")
    subprocess.run([sys.executable,"scripts/web/write-build-provenance.py",str(site)],check=True)
    wasm=[site/"pkg/quprs_web_bg.wasm",engines/"gpmc.wasm",engines/"phase.wasm"]
    wasm+=list(raw.glob("*.wasm"))
    assert len(wasm)==4,wasm
    with (E/"memory-limits.json").open("w") as f:subprocess.run([sys.executable,"scripts/web/check-wasm-limits.py",*map(str,wasm)],stdout=f,check=True)
    assert not any(p.is_symlink() for p in site.rglob("*"))
    R.update(status="W4_EXPERIMENTAL_SITE_ASSEMBLY_PASS",files={str(p.relative_to(site)):sha(p) for p in site.rglob("*") if p.is_file()})
    print(R["status"],flush=True)
try:main()
finally:(E/"site-receipt.json").write_text(json.dumps(R,indent=2)+"\n")
