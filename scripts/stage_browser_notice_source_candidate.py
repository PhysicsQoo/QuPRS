#!/usr/bin/env python3
"""Stage a notice/source-only Browser distribution candidate. No WASM rebuild."""
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile
from review_existing_source_delivery import TREE, SOURCE, file_sha, require, sha
from review_unified_distribution import PINS, REV, browser, digest_map, read
from review_core_target_notices import graph
from prepare_browser_core_vendor import assemble, NATIVE, LOCK, SUPPLEMENT

TARGET_ZIP="7a8e860aed718751adb0466d7b81c7bbfb06b432cc820fb95a06a9d675c51344"
PAYLOAD="2ae1c3854bec54003876ac9c0afa68b1da6d3b361e8b9958824aaadd8155ee33"
SOURCE_INDEX="ee2ab0c0285ce8f766d388675c010e53a93c6f1263ae4e786fca26b9f04665ad"
COMMON="50dddc992cb39fe3837d18dbeeba2465d75f0e8981c69a54348ea2be2f309f49"
NATIVE_ZIP="301395980f28806a2c20d4d39c2599478e9fd3e70a29ef63cdda51c028b1e23a"

def encode(x):return (json.dumps(x,indent=2,sort_keys=True)+"\n").encode()
def add(z,n,b):
    info=zipfile.ZipInfo(n,(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;z.writestr(info,b)

def main():
    project,inp,out=(Path(x).resolve() for x in sys.argv[1:4]);out.mkdir(parents=True,exist_ok=True)
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=project,text=True).strip()==REV,"source revision")
    require(subprocess.check_output(["git","rev-parse","HEAD^{tree}"],cwd=project,text=True).strip()==TREE,"source tree")
    for n,h in {"browser":PINS["browser"][1],"target":TARGET_ZIP,"source-index":SOURCE_INDEX,"inventory":COMMON,"rust-source":NATIVE_ZIP}.items():
        require(file_sha(inp/(n+".zip"))==h,"input ZIP "+n)
    with zipfile.ZipFile(inp/"inventory.zip") as z:
        manifest=read(z,"third-party-manifest.json");common=json.loads(manifest)
    with zipfile.ZipFile(inp/"source-index.zip") as z:
        index=read(z,"source-relink-index.json");guide=read(z,"SOURCE_DELIVERY.md")
    require(json.loads(index)["source_archive_sha256"]==SOURCE and common["engineering_tree"]==TREE,"common source mapping")
    with zipfile.ZipFile(inp/"target.zip") as z:
        target=read(z,"core-target-notice-review.json");r=json.loads(target)
        payload=read(z,"quprs-core-notice-payload.zip")
        supplement=read(z,"browser-lock-source-supplement.zip")
    require(r["status"]=="WASM_CORE_NOTICE_PAYLOAD_CANDIDATE_ONLY" and r["engineering_tree"]==TREE and r["cargo_lock_sha256"]==LOCK and r["source_archive_sha256"]==NATIVE and not r["missing_notice_candidates"] and len(r["normal_registry_components"])==44,"target receipt")
    require(sha(payload)==PAYLOAD and sha(supplement)==SUPPLEMENT,"notice/source payload digests")
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        require(read(z,"core-target-notice-review.json")==target,"notice receipt")
        hashes=digest_map(z);hashes.pop("core-target-notice-review.json")
        require(hashes==r["payload"] and all(n.startswith("licenses/quprs-core/") for n in hashes),"notice file manifest")
        notices={n:read(z,n) for n in hashes}
    with tempfile.TemporaryDirectory() as tmp:
        temp=Path(tmp);native=temp/"native.tar.gz";sup=temp/"supplement.zip";sup.write_bytes(supplement)
        with zipfile.ZipFile(inp/"rust-source.zip") as z:
            receipt=json.loads(read(z,"source-candidate.json"))
            require(receipt["archive"]["sha256"]==NATIVE,"native archive receipt")
            with z.open(receipt["archive"]["name"]) as src,native.open("wb") as dst:shutil.copyfileobj(src,dst)
        vendor=assemble(native,sup,project/"rust/Cargo.lock",temp/"offline")
        pairs,_=graph(project,vendor,"normal")
        require(pairs-{("quprs","0.18.0"),("quprs-web","0.18.0")}=={(x["component"],x["version"]) for x in r["normal_registry_components"]},"recipient offline dependency graph")
    print("RECIPIENT_OFFLINE_GRAPH_PASS",len(r["normal_registry_components"]),flush=True)
    # Export exact first-party workspace sources, not an additional build.
    workspace=subprocess.check_output(["git","archive","--format=tar.gz","--prefix=quprs-core-source/",REV,"rust","LICENSE.md","NOTICE.md"],cwd=project,timeout=120)
    recipe=("# QuPRS browser core — rebuild inputs (release candidate)\n\n"
      "The original WASM and JS glue are unchanged. The workspace archive is exported from "+REV+".\n\n"
      "1. Extract quprs-core-workspace.tar.gz.\n"
      "2. Obtain the shared native source archive (SHA256 "+SOURCE+") from the permanent release source delivery location; that URL is pending admission. Extract its nested quprs-native-rust-source-candidate.tar.gz (SHA256 "+NATIVE+").\n"
      "3. Run Python 3.12+ prepare_browser_core_vendor.py NATIVE.tar.gz browser-lock-source-supplement.zip quprs-core-source/rust/Cargo.lock NEW_OUTPUT_DIR. This verifies all registry sources without network or compilation.\n"
      "4. Install Rust 1.100.1 with wasm32-unknown-unknown target and wasm-bindgen CLI 0.2.100. From the extracted project run (replace /absolute/vendor with the printed vendor path):\n\n"
      "```sh\nQUPRS_SOLVER_PROVISION=external RUSTFLAGS='-C link-arg=--max-memory=536870912' cargo build --locked --offline --manifest-path rust/Cargo.toml --release --target wasm32-unknown-unknown -p quprs-web --config 'source.crates-io.replace-with=\\\"vendored-sources\\\"' --config 'source.vendored-sources.directory=\\\"/absolute/vendor\\\"'\nwasm-bindgen rust/target/wasm32-unknown-unknown/release/quprs_web.wasm --target web --out-dir web/pkg\n```\n\n"
      "The offline vendor reconstruction and target dependency graph have been checked; a rebuilt WASM is not asserted byte-identical and was not built by this packaging check. Rust toolchain notices and target registry notices are in the site license directory. GPMC, RaWMoCS and phase bridge retain their separate original source paths.\n").encode()
    prefix="engines/sources/quprs-core/"
    additions={**notices,prefix+"quprs-core-workspace.tar.gz":workspace,
      prefix+"browser-lock-source-supplement.zip":supplement,
      prefix+"prepare_browser_core_vendor.py":(Path(__file__).with_name("prepare_browser_core_vendor.py")).read_bytes(),
      prefix+"REBUILD.md":recipe,
      "third-party-manifest.json":manifest,"source-relink-index.json":index,"SOURCE_DELIVERY.md":guide,"core-target-notice-review.json":target,
      "THIRD_PARTY_NOTICES.md":("# Third-party notices and source delivery — QuPRS v0.18.0 candidate\n\n"
        "QuPRS first-party MIT terms are in LICENSE.md; original attribution remains in NOTICE.md. Third-party terms are not replaced.\n\n"
        "- QuPRS browser core: 44 registry normal-resolution components, with 93 original notice/toolchain files in licenses/quprs-core/. The target inventory is core-target-notice-review.json.\n"
        "- Core source and offline reconstruction: engines/sources/quprs-core/REBUILD.md. Shared native source delivery is still pending a durable public URL.\n"
        "- GPMC: engines/sources/gpmc-mpfr-browser-source.tar.gz. Phase bridge: engines/sources/quprs-phase-bridge/REBUILD.md.\n"
        "- RaWMoCS: engines/rawmocs-v0.5.1/ retains the exact official binary, source and licenses.\n"
        "- Cross-product source mapping: third-party-manifest.json and SOURCE_DELIVERY.md.\n\n"
        "This is an internal packaging candidate, not a release authorization or final legal clearance.\n").encode()}
    with zipfile.ZipFile(inp/"browser.zip") as z:
        original=digest_map(z);old=browser(z)
        root,=[n.removesuffix("source-sha.txt") for n in original if PurePosixPath(n).name=="source-sha.txt"]
        require(old==common["distributions"]["browser"] and r["core_wasm_sha256"]==old["build_provenance"]["core_wasm_sha256"],"browser identity")
        require(not set(root+n for n in additions)&set(original),"addition collision")
        notice=root+"NOTICE.md";prior=read(z,notice)
        changed=prior+b"\n\n## Distribution-specific license and source index\n\nSee [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the additional WASM core notices, source and corresponding-source delivery index.\n"
        provenance={"schema":1,"status":"BROWSER_NOTICE_SOURCE_PACKAGING_CANDIDATE_ONLY","engineering_tree":TREE,"source_revision":REV,
          "input_site_zip_sha256":PINS["browser"][1],"original_file_hashes":original,"notice_original_sha256":sha(prior),"notice_updated_sha256":sha(changed),
          "additions":{n:sha(b) for n,b in sorted(additions.items())},"native_source_sha256":SOURCE,"public_native_source_verified":False,"publication_authorized":False,"distribution_authorized":False,"third_party_rebuilds":0}
        additions["DISTRIBUTION_PROVENANCE.json"]=encode(provenance)
        site=out/"quprs-v0.18.0-browser-notice-source-candidate.zip"
        with zipfile.ZipFile(site,"w") as dst:
            for n in sorted(original):
                add(dst,n,changed if n==notice else read(z,n))
            for n,b in sorted(additions.items()):add(dst,root+n,b)
    with zipfile.ZipFile(site) as z:
        final=digest_map(z);candidate=browser(z)
        require(candidate["build_provenance"]==old["build_provenance"] and candidate["components"]==old["components"],"WASM/source provenance changed")
        require(set(final)==set(original)|{root+n for n in additions},"final inventory")
        require(all(final[n]==h for n,h in original.items() if n!=notice),"non-notice original bytes changed")
        require(final[notice]==sha(changed) and all(final[root+n]==sha(b) for n,b in additions.items()),"new file hashes")
    receipt={**provenance,"site_zip_sha256":file_sha(site),"unchanged_original_files":len(original)-1,"added_files":len(additions),"final_files":len(final),"wasm_members_unchanged":4,"recipient_offline_vendor_verified":True}
    (out/"browser-packaging-receipt.json").write_bytes(encode(receipt))
    print(receipt["status"],"unchanged",len(original)-1,"changed_notice",1,"added",len(additions),"WASM",4,"site_sha256",receipt["site_zip_sha256"],flush=True)

if __name__=="__main__":main()
