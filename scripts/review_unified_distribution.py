#!/usr/bin/env python3
"""Read-only cross-product release inventory. No license clearance or publication."""
import email.parser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import zipfile
from review_existing_source_delivery import TREE, SOURCE, require, sha, file_sha

REV="c40c70ac0f0f5614891adc299dd4b7d1e6884e59"
PINS={
 "browser":(15355691145,"485fa3ede4c4d434893d451faf33bd747662b2d5d01aa255e22d296f4776b352"),
 "sdist":(15352022217,"ff5557cbd70786d3fe3ff5016a8324dd814eccf92d3ef4ca1317a0661765b37f"),
 "crate":(15358070495,"ef2b671192fd45aeec123d6a5ea42f06a3bc860c672d0d3265577a25b6d24607"),
 "request":(15357115373,"8000d9b74b04ef987bb7db81b57dfd5059425921c4dab2d9480074c7362445d3"),
 "relink":(15354568205,"4599531b8bac0d186b78bc63911080fd271e1a96b1ae4e5c84544e9ce8a20844"),
}
REQUEST="e1ff933549422f6bf012f08465e1aa232e844162abd58e611fbcad02009b4fc1"
CRATE="00ab97d47f4e14c69141994c796d85fb0547d10fa0221775a189aab679822ee7"
RAW_VERSION="0.5.1"
RAW_REV="793886f3408ad3c8f02655011a9778913a65060c"
RAW_PIN={
 "rawmocs-0.5.1-wasm.zip":"f3caf3de3bcdb2beeda4b635f9da8cde9443bc2ff1758391be8c411a61927081",
 "rawmocs-0.5.1-wasm-source.zip":"86dae613548c9b6e274e89d6d2f30c6bfa5c16ef5b9cda22ada2eb3d33fd6554",
 "wasm-provenance.json":"d68da0551135babfc710af7be40f5aa8319c03f9c1244c2d967f02fc10f3bb30",
 "wasm-review.json":"a9febd7d27d26c28516b06db45d79a6b2c234d15c88b90c866923d8c4e830008",
 "wasm-SHA256SUMS":"13e13612e33cf9b2df86036d4234c65e343c80f24eb4d72a6cd71c3a5173017c",
}

def read(z,n):
    require(z.namelist().count(n)==1,"missing or duplicate "+n)
    return z.read(n)

def digest_map(z):
    names=z.namelist()
    require(len(names)==len(set(names)),"duplicate ZIP members")
    for n in names:
        p=PurePosixPath(n)
        require(not p.is_absolute() and ".." not in p.parts and "\\" not in n,"unsafe path "+n)
    return {n:sha(z.read(n)) for n in names if not n.endswith("/")}

def candidate_notice(n):
    return PurePosixPath(n).name.upper().startswith(("LICENSE","LICENCE","COPYING","COPYRIGHT","NOTICE"))

def source_package(data):
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
        members=t.getmembers()
        names=[n.name for n in members]
        require(len(names)==len(set(names)),"duplicate source package members")
        for n in members:
            require(not PurePosixPath(n.name).is_absolute() and ".." not in PurePosixPath(n.name).parts,"unsafe source package path")
        notices={n.name:sha(t.extractfile(n).read()) for n in members if n.isfile() and candidate_notice(n.name)}
        roots={n.name:sha(t.extractfile(n).read()) for n in members if n.isfile() and len(PurePosixPath(n.name).parts)==2 and candidate_notice(n.name)}
        require(any(PurePosixPath(n).name=="LICENSE.md" for n in roots),"first-party license absent")
        return {"sha256":sha(data),"notice_candidates":notices,"root_notices":roots,"members":len(members),
                "scope":"actual source archive; runtime dependency licenses not inferred"}

def browser(z):
    hashes=digest_map(z)
    p,=[n for n in hashes if PurePosixPath(n).name=="source-sha.txt"]
    prefix=p.removesuffix("source-sha.txt")
    def get(n):return read(z,prefix+n)
    def h(n):return sha(get(n))
    def obj(n):return json.loads(get(n))
    require(get("source-sha.txt").decode().strip()==REV,"browser source identity")
    b=obj("build-provenance.json");g=obj("engines/PROVENANCE.json");r=obj("engines/RAWMOCS_PROVENANCE.json")
    require(b["source_sha"]==REV and b["core_wasm_sha256"]==h("pkg/quprs_web_bg.wasm"),"browser core binding")
    require(g["revision"]=="93cae8dbf2da967e34fea8b7f40bc8f98362e2e0","GPMC source revision")
    gp="engines/sources/gpmc-mpfr-browser-source.tar.gz"
    require(b["gpmc_wasm_sha256"]==g["sha256"]["gpmc.wasm"]==h("engines/gpmc.wasm"),"GPMC wasm binding")
    require(g["sha256"]["sources/gpmc-mpfr-browser-source.tar.gz"]==h(gp),"GPMC source binding")
    require(r["version"]==RAW_VERSION and r["revision"]==RAW_REV and r["release_id"]==462740910,"RaWMoCS identity")
    raw="engines/rawmocs-v0.5.1/"
    for n,d in RAW_PIN.items():
        require(h(raw+n)==d,"official RaWMoCS asset "+n)
    for key in ("files","phase_sha256","phase_source_sha256"):
        for n,d in r[key].items():
            require(h("engines/"+n)==d,"companion "+n)
    with zipfile.ZipFile(io.BytesIO(get(raw+"rawmocs-0.5.1-wasm.zip"))) as az:
        official=digest_map(az)
        for n,d in official.items():
            require(h(raw+n)==d,"official extracted asset "+n)
    require(b["rawmocs_wasm_sha256"] in [d for n,d in official.items() if n.endswith(".wasm")],"RaWMoCS wasm binding")
    require(b["phase_wasm_sha256"]==h("engines/phase.wasm"),"phase wasm binding")
    phase="engines/sources/quprs-phase-bridge/"
    for n in ("LICENSE.md","NOTICE.md","REBUILD.md","SOURCE-LOCATION.txt"):
        h(phase+n)
    with tarfile.open(fileobj=io.BytesIO(get(gp)),mode="r:gz") as t:
        members=[n.name for n in t.getmembers() if n.isfile()]
        g_sources={n:sha(t.extractfile(n).read()) for n in members if candidate_notice(n) or n.endswith(("REBUILD.md",".tar.gz",".tar.xz",".tar.bz2"))}
    require(any(n.endswith("REBUILD.md") for n in g_sources),"GPMC rebuild recipe")
    with zipfile.ZipFile(io.BytesIO(get(raw+"rawmocs-0.5.1-wasm-source.zip"))) as az:
        raw_sources=digest_map(az)
    return {"source_revision":REV,"build_provenance":b,"root_notices":{n:h(n) for n in ("LICENSE.md","NOTICE.md")},
      "components":[
       {"component":"QuPRS browser core","artifact":"pkg/quprs_web_bg.wasm","sha256":b["core_wasm_sha256"],"license_scope":"MIT first-party plus target-specific Rust dependency review","source_revision":REV,"review":"target-specific linked notices pending"},
       {"component":"GPMC browser","artifact":"engines/gpmc.wasm","sha256":b["gpmc_wasm_sha256"],"source":gp,"source_sha256":h(gp),"source_notice_and_archive_candidates":g_sources,"review":"source bytes verified; applicable Emscripten/GNU linkage review pending"},
       {"component":"RaWMoCS browser","version":RAW_VERSION,"revision":RAW_REV,"sha256":b["rawmocs_wasm_sha256"],"official_assets":{raw+n:d for n,d in RAW_PIN.items()},"source_members":raw_sources,"review":"official bytes and extracted payload verified; consumer redistribution review pending"},
       {"component":"QuPRS phase bridge","artifact":"engines/phase.wasm","sha256":b["phase_wasm_sha256"],"source":phase,"shared_gnu_source":gp,"source_files":r["phase_source_sha256"],"review":"source bytes verified; relink applicability pending"}],
      "site_notice_candidates":{n.removeprefix(prefix):d for n,d in hashes.items() if candidate_notice(n)},
      "site_files":len(hashes),"public_delivery_verified":False}

def main():
    inp,out=map(Path,sys.argv[1:3])
    for n,(i,d) in PINS.items():
        require(file_sha(inp/(n+".zip"))==d,"input ZIP "+n)
    review=json.loads((out/"source-delivery-review.json").read_text())
    require(review["tree"]==TREE and review["source_sha256"]==SOURCE and not review["missing_exact_root_notice_matches"],"native review")
    with zipfile.ZipFile(inp/"request.zip") as z:
        data=read(z,"v0.18.0-release-request-candidate.json")
        require(sha(data)==REQUEST,"request digest")
        request=json.loads(data)
    require(request["engineering_tree"]==TREE and request["dev_revision"]==REV and request["distribution_authorized"] is False,"request identity")
    wheels={}
    with zipfile.ZipFile(inp/"binding.zip") as z:
        for n,row in request["wheels"].items():
            data=read(z,row["platform"]+"/"+n)
            require(sha(data)==row["sha256"]==review["wheels"][row["platform"]]["sha256"],"wheel identity")
            with zipfile.ZipFile(io.BytesIO(data)) as whl:
                metadata,=[p for p in whl.namelist() if p.endswith(".dist-info/METADATA")]
                prefix=metadata.removesuffix("METADATA")+"licenses/"
                meta=email.parser.BytesParser().parsebytes(read(whl,metadata))
                names=meta.get_all("License-File",[])
                require(len(names)==len(set(names)),"duplicate license path")
                declared={p:sha(read(whl,prefix+p)) for p in names}
                require("LICENSE.md" in declared and "NOTICE.md" in declared,"wheel root notices")
                wheels[row["platform"]]={"filename":n,"sha256":row["sha256"],"license_expression":meta.get("License-Expression"),"license_files":declared,
                 "native_component_evidence":review["wheels"][row["platform"]],"source_sha256":SOURCE}
    with zipfile.ZipFile(inp/"sdist.zip") as z:
        sdist=source_package(read(z,request["sdist"]["name"]))
    require(sdist["sha256"]==request["sdist"]["sha256"],"sdist binding")
    with zipfile.ZipFile(inp/"crate.zip") as z:
        crate=source_package(read(z,"quprs-0.18.0.crate"))
    require(crate["sha256"]==CRATE,"crate binding")
    with zipfile.ZipFile(inp/"browser.zip") as z:
        web=browser(z)
    with zipfile.ZipFile(inp/"relink.zip") as z:
        relink=json.loads(read(z,"relink-witness.json"))
        require(relink["tree"]==TREE and relink["status"]=="QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and relink["modified_wheel_distributed"] is False,"relink identity")
    result={"schema":1,"status":"UNIFIED_DISTRIBUTION_INVENTORY_ONLY","version":"0.18.0","engineering_tree":TREE,"request_sha256":REQUEST,
        "inputs":{n:{"artifact_id":i,"zip_sha256":d} for n,(i,d) in PINS.items()},
        "distributions":{"python_wheels":wheels,"python_sdist":sdist,"rust_crate":crate,"browser":web},
        "native_source":{"sha256":SOURCE,"root_components":review["root_sources"],"system_inputs":review["system_source_inputs"],"members_verified":review["source_members_verified"],"relink_scope":request["relink_scope"]},
        "remaining":["applicable target-specific license expression and source-only/linked component review","complete static/system relink obligations beyond representative native witness","public source delivery and browser Pages readback","explicit owner authorization"],
        "distribution_authorized":False,"publication_authorized":False,"third_party_rebuilds":0}
    (out/"third-party-manifest.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    lines=["# QuPRS v0.18.0 — Distribution notice and source index (review candidate)","",
      "This index supplements, not replaces, LICENSE.md, NOTICE.md or upstream license texts. No distribution approval is conferred.","",
      "## Native / Python","",
      "Native source bundle SHA256: "+SOURCE,
      "Relink witness scope: "+request["relink_scope"],""]
    for p,row in sorted(wheels.items()):
        lines.append("- "+p+": "+row["filename"]+" — "+str(len(row["license_files"]))+" declared license files; License-Expression: "+str(row["license_expression"]))
    for name,row in (("sdist",sdist),("crate",crate)):
        lines.append("- "+name+": "+", ".join(row["root_notices"])+"; "+str(len(row["notice_candidates"]))+" notice candidates")
    lines+=["","## Browser","", "- Root LICENSE.md and NOTICE.md verified in the tested site.",
      "- GPMC and phase bridge: engines/sources/gpmc-mpfr-browser-source.tar.gz and engines/sources/quprs-phase-bridge/REBUILD.md.",
      "- RaWMoCS: engines/rawmocs-v0.5.1/ (exact upstream WASM, source ZIP, review and provenance).",
      "- QuPRS core: source revision "+REV+"; target-specific dependency coverage still to be reviewed.",
      "","## Remaining holds",""]+["- "+x for x in result["remaining"]]
    (out/"THIRD_PARTY_NOTICES.md").write_text("\n".join(lines)+"\n")
    print(result["status"],"wheels",len(wheels),"sdist",sdist["members"],"crate",crate["members"],"browser_components",len(web["components"]),"site_files",web["site_files"],flush=True)
    for p,row in sorted(wheels.items()):
        print("WHEEL_LICENSE_INVENTORY",p,len(row["license_files"]),row["license_expression"],flush=True)
    print("SOURCE_PACKAGE_ROOT_NOTICES","sdist",list(sdist["root_notices"]),"crate",list(crate["root_notices"]),flush=True)

if __name__=="__main__":
    main()
