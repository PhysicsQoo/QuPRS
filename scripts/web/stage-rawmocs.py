#!/usr/bin/env python3
"""Stage exact official release assets and current-source QuPRS phase bridge."""
import hashlib, importlib.util, json, shutil, sys, tempfile, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("rawmocs_release",ROOT/"scripts/web/rawmocs-release.py")
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stage(counter,site):
    p=release.load();release.check(p)
    v=p["version"];engines=site/"engines"
    raw=engines/f"rawmocs-v{v}"
    if raw.exists():raise ValueError("unexpected existing RaWMoCS directory")
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        release.require(release.metadata(v)==p,"release metadata changed")
        m=release.verify_downloads(p,d)
        with zipfile.ZipFile(d/f"rawmocs-{v}-wasm.zip") as z:z.extractall(raw)
        # Exact approved binary, corresponding source and provenance are retained.
        for n in (f"rawmocs-{v}-wasm.zip",f"rawmocs-{v}-wasm-source.zip",
                  "wasm-provenance.json","wasm-review.json","wasm-SHA256SUMS"):
            shutil.copy2(d/n,raw/n)
    gpmc=json.loads((counter/"PROVENANCE.json").read_text())
    phase={}
    for n in ("phase.js","phase.wasm","phase-worker.js"):
        h=sha(counter/n)
        release.require(h==gpmc["sha256"][n],"phase build checksum mismatch")
        if n=="phase-worker.js":
            release.require(h==sha(ROOT/"web/engines"/n),"phase worker source mismatch")
        shutil.copy2(counter/n,engines/n);phase[n]=h
    src=engines/"sources"/"quprs-phase-bridge"
    src.mkdir()
    for n in ("scripts/web/phase-bridge.cc","scripts/web/PhaseWeights.hpp",
              "rust/quprs/native/mpfr_weight_bridge.c","web/engines/phase-worker.js",
              "scripts/web/build-counter.sh","scripts/web/REBUILD.md","LICENSE.md","NOTICE.md"):
        shutil.copy2(ROOT/n,src/Path(n).name)
    # Original GMP/MPFR source tarballs and licenses already reside in the
    # adjacent GPMC corresponding-source archive. Keep an explicit local link.
    (src/"SOURCE-LOCATION.txt").write_text("GNU sources and licenses: ../gpmc-mpfr-browser-source.tar.gz\nSee REBUILD.md for phase bridge linking commands.\n")
    companion={"version":v,"revision":p["revision"],"release_id":p["release_id"],
      "distribution_zip_sha256":p["assets"][f"rawmocs-{v}-wasm.zip"]["sha256"],
      "provenance_sha256":p["assets"]["wasm-provenance.json"]["sha256"],
      "files":{str(f.relative_to(engines)):sha(f) for f in raw.rglob("*") if f.is_file()},
      "phase_sha256":phase,
      "phase_source_sha256":{str(f.relative_to(engines)):sha(f) for f in src.iterdir()}}
    (engines/"RAWMOCS_PROVENANCE.json").write_text(json.dumps(companion,indent=2)+"\n")
    print("RAWMOCS_PRODUCTION_ASSEMBLY_PASS",v)
if __name__=="__main__":stage(*map(Path,sys.argv[1:]))
