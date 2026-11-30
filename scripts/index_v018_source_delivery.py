#!/usr/bin/env python3
"""Index existing exact source/relink evidence, without rewriting source bytes.
The output distinguishes actual receipts from proposed recipient instructions.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import zipfile
from review_existing_source_delivery import TREE, SOURCE, SOURCE_ZIP, require, file_sha, sha
from review_unified_distribution import PINS, REV, read

PIN={
 "source":SOURCE_ZIP,
 "inventory":"50dddc992cb39fe3837d18dbeeba2465d75f0e8981c69a54348ea2be2f309f49",
 "browser-public":"996f2de506de85de9a8cfafd2cd4c17c35fdac5358b1012342374456a1e10c05",
 "relink":PINS["relink"][1],
}

def main():
    inp,out=map(Path,sys.argv[1:3])
    for n,h in PIN.items():
        require(file_sha(inp/(n+".zip"))==h,"input ZIP "+n)
    with zipfile.ZipFile(inp/"inventory.zip") as z:
        m=json.loads(read(z,"third-party-manifest.json"))
    require(m["engineering_tree"]==TREE and m["status"]=="UNIFIED_DISTRIBUTION_INVENTORY_ONLY" and m["native_source"]["sha256"]==SOURCE,"inventory")
    with zipfile.ZipFile(inp/"browser-public.zip") as z:
        web=json.loads(read(z,"browser-public-delivery.json"))
    require(web["status"]=="PUBLIC_DEV_BROWSER_BYTES_PASS" and web["engineering_tree"]==TREE and web["source_revision"]==REV and len(web["verified_files"])==web["expected_files"]==200 and not web["errors"],"browser receipt")
    with zipfile.ZipFile(inp/"relink.zip") as z:
        relink=json.loads(read(z,"relink-witness.json"))
        require(relink["tree"]==TREE and relink["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and relink["modified_wheel_distributed"] is False,"native witness")
        for n in ("original.log","modified.log"):
            require(b"QUPRS_RELINK_API_PASS" in read(z,n),"native witness log")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        source=root/"source.tar.gz"
        with zipfile.ZipFile(inp/"source.zip") as z:
            manifest=json.loads(read(z,"versioned-source-only-manifest.json"))
            with z.open("quprs-v0.18.0-source-only-candidate.tar.gz") as src,source.open("wb") as dst:
                shutil.copyfileobj(src,dst)
        require(file_sha(source)==SOURCE and manifest["tree"]==TREE and manifest["distribution_authorized"] is False,"sealed source identity")
        files=manifest["sources"]
        require(len(files)==134,"source member count")
        with tarfile.open(source) as t:
            require(set(n.name for n in t.getmembers())==set(files)|{"source-only-manifest.json"},"source inventory")
            require(json.load(t.extractfile("source-only-manifest.json"))==manifest,"manifest")
            current_guide=t.extractfile("BUILD-INPUTS.md").read().decode()
            rust_path,=[n for n in files if n.startswith("rust/")]
            with t.extractfile(rust_path) as src,(root/"rust.tar.gz").open("wb") as dst:shutil.copyfileobj(src,dst)
            require(file_sha(root/"rust.tar.gz")==files[rust_path]==manifest["rust_source_sha256"]==relink["source_sha256"],"Rust source witness binding")
            with tarfile.open(root/"rust.tar.gz") as rt:
                rebuild,=[n for n in rt.getmembers() if n.isfile() and PurePosixPath(n.name).name=="REBUILD.md" and len(PurePosixPath(n.name).parts)==2]
                rust_guide=rt.extractfile(rebuild).read().decode()
                require("offline" in rust_guide,"offline source recipe")
            repos=m["native_source"]["root_components"]
            for row in repos:
                require(files[row["archive"]]==row["archive_sha256"],"upstream source path")
            provenance={n:files[n] for n in files if n.startswith("provenance/")}
            other={n:files[n] for n in files if n.startswith(("external/","ubuntu/","homebrew/","gitlinks/")) and n not in {r["archive"] for r in repos}}
    # This ledger is a sidecar, not an alternate source archive or a legal determination.
    status={
      "rust_native":{"status":"REPRESENTATIVE_MODIFIED_MPFR_WITNESS_PASS","source":rust_path,"sha256":files[rust_path],"recipe":rebuild.name,"scope":m["native_source"]["relink_scope"]},
      "gpmc_native":{"status":"SOURCE_AND_RECIPE_MAPPED_RELINK_REVIEW_PENDING","source":next(r["archive"] for r in repos if r["repository"]=="PhysicsQoo/GPMC")},
      "ganak_native":{"status":"SOURCE_AND_RECIPE_MAPPED_RELINK_REVIEW_PENDING","source":next(r["archive"] for r in repos if r["repository"]=="meelgroup/ganak")},
      "browser":{"status":"PUBLIC_DEV_BYTES_PASS_STABLE_DELIVERY_PENDING","source_revision":REV,"public_url":web["public_url"],"files":200},
    }
    ledger={"schema":1,"status":"SOURCE_RELINK_INDEX_ONLY","tree":TREE,"source_archive_sha256":SOURCE,"source_members":files,
      "routes":status,"upstream_components":repos,"system_and_other_source_inputs":other,"provenance_receipts":provenance,
      "distribution_authorized":False,"publication_authorized":False,"public_native_source_verified":False,
      "remaining":["review applicable GNU LGPL versions and usable recipient relink routes for each static linkage","review source-only notices and actual linked components","durable public native source URL and anonymous checksum readback","owner-approved stable request and immutable stable Playground"],
      "third_party_rebuilds":0}
    out.mkdir(parents=True,exist_ok=True)
    (out/"source-relink-index.json").write_text(json.dumps(ledger,sort_keys=True,indent=2)+"\n")
    lines=["# QuPRS v0.18.0 — Source delivery and relink index (candidate)","",
      "The original source archives remain unchanged. This index is not a legal approval or a claim that every platform has a tested relink route.","",
      "## Native source bundle","", "SHA256: "+SOURCE,"","The permanent public URL is pending. After source redistribution approval, publish the exact archive and verify its anonymous download against this SHA256.","",
      "### Rust native extension","", "- Archive: "+rust_path,"- Recipe inside archive: "+rebuild.name,
      "- Representative witness: Linux x64 CP312 vendored MPFR, original and modified API PASS; modified wheel not distributed.",
      "- Use the archive's offline Cargo vendor configuration and locked sources. This is not a witness for the external Ganak executable or all platform libraries.","",
      "### External solvers and libraries","", "Exact upstream source archive and original build recipe paths:"]
    for r in repos:
        lines+=["- "+r["repository"]+" @ "+r["revision"]+" — "+r["archive"]+" (SHA256 "+r["archive_sha256"]+")"]
        lines+=["  - "+n+" (SHA256 "+d+")" for n,d in sorted(r["build_recipes"].items())]
    lines+=["","Ganak: original release CMake recipe, pinned dependency sources and archived platform inputs; static external relink applicability and a usable recipient recipe remain under review. Do not modify or rebuild shipped upstream binaries just to generate this index.","",
      "GPMC: exact upstream native source and platform input records; inspect replaceable dynamic library route or relevant static route as appropriate.","",
      "## System and additional source inputs","","See source-relink-index.json for complete 134 member mapping; selected external inputs:"]
    lines+=["- "+n+" — "+h for n,h in sorted(other.items())]
    lines+=["","## Browser","", "- Tested dev site: "+web["public_url"]+" (200/200 exact byte readbacks across two receipts). Mutable dev is not permanent stable delivery.",
      "- GPMC: engines/sources/gpmc-mpfr-browser-source.tar.gz (includes REBUILD.md).",
      "- Phase bridge: engines/sources/quprs-phase-bridge/REBUILD.md and the shared GNU source archive.",
      "- RaWMoCS: engines/rawmocs-v0.5.1/ (official WASM ZIP, corresponding-source ZIP and reviewed provenance).",
      "- Core WASM: exact source revision "+REV+"; target-specific dependency notice/source review remains.","",
      "## Remaining holds",""]+["- "+x for x in ledger["remaining"]]
    (out/"SOURCE_DELIVERY.md").write_text("\n".join(lines)+"\n")
    print(ledger["status"],"members",len(files),"upstream",len(repos),"other_source_inputs",len(other),"provenance",len(provenance),"browser_public",len(web["verified_files"]),flush=True)
    print("NATIVE_RUST_RECIPE",rebuild.name,"witness",status["rust_native"]["scope"],flush=True)
    print("SEALED_BUILD_INPUTS_GUIDE",current_guide.replace("\n"," "),flush=True)
    for n in sorted(other):print("SOURCE_INPUT",n,files[n],flush=True)

if __name__=="__main__":
    main()
