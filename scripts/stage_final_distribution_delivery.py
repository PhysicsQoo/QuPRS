#!/usr/bin/env python3
"""Stage recipient source pointers in exact wheels and site, without rebuilding.
The proposed versioned public URLs are deliberately not marked verified.
"""
import base64
import csv
import email.parser
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import zipfile
from review_existing_source_delivery import TREE,SOURCE,require,sha,file_sha
from review_unified_distribution import REV,read,digest_map,REQUEST

PINS={
 "binding":"16afd1126a63bcd9e8fa75f074260d2f546566bb4658361f5ab899dd9938e1d3",
 "browser":"8a369f530a151cdf426075ea330316cd52cd7b3fad199d921058a30ef467bfbf",
 "inventory":"50dddc992cb39fe3837d18dbeeba2465d75f0e8981c69a54348ea2be2f309f49",
 "index":"ee2ab0c0285ce8f766d388675c010e53a93c6f1263ae4e786fca26b9f04665ad",
 "route":"cf7fb16ec5c85114008cf7f6181c050dc90da85830e28ab0fecca450a46ff9c1",
 "request":"8000d9b74b04ef987bb7db81b57dfd5059425921c4dab2d9480074c7362445d3",
 "witness":"ec7691a71bd1fd48c8d9747bda7ca87070c16ff993cdae2c6b8f943321d3f022",
}
SITE="6d39272fb6975094f0e5f8d634f762c5b79e05a2becf4d457a347d498034a9b6"
BASE="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.0/"
SOURCE_NAME="quprs-v0.18.0-source-only-candidate.tar.gz"
GUIDE_NAME="quprs-v0.18.0-source-delivery.zip"
SOURCE_URL=BASE+SOURCE_NAME
GUIDE_URL=BASE+GUIDE_NAME
SOURCE_NOTICE=(
 "\n\n## Corresponding source and relinking — QuPRS v0.18.0\n\n"
 "QuPRS first-party MIT terms do not replace third-party license terms. The "
 "GNU numerical libraries are provided under their applicable upstream terms; "
 "the applicable GPL/LGPL license texts and copyright notices are in the distributed license files. "
 "Nothing in QuPRS's terms restricts modification of the LGPL-covered libraries or reverse engineering "
 "for debugging such modifications as permitted by the applicable license.\n\n"
 "Matching source archive: "+SOURCE_URL+"\n\nSHA256: "+SOURCE+"\n\n"
 "Source inventory, reconstruction and relink instructions: "+GUIDE_URL+"\n\n"
 "For separately rebuilt solver executables, set QUPRS_GANAK_PATH or QUPRS_GPMC_PATH "
 "to the user's own executable. Follow the source-delivery guide for the native Rust extension "
 "and platform-specific library inputs. Upstream license terms continue to apply.\n"
).encode()

def encode(v):return (json.dumps(v,sort_keys=True,indent=2)+"\n").encode()
def add(z,n,b):
    i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED;i.external_attr=0o100644<<16;z.writestr(i,b)
def record_hash(b):return "sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=")

def records(entries,record):
    stream=io.StringIO(newline="");writer=csv.writer(stream,lineterminator="\n")
    for n,b in sorted(entries.items()):
        writer.writerow([n,"",""] if n==record else [n,record_hash(b),len(b)])
    return stream.getvalue().encode()

def verify_record(entries,record):
    rows=list(csv.reader(io.StringIO(entries[record].decode())))
    require(len(rows)==len(entries) and {r[0] for r in rows}==set(entries),"RECORD inventory")
    for n,h,s in rows:
        require((not h and not s) if n==record else (h==record_hash(entries[n]) and s==str(len(entries[n]))),"RECORD digest "+n)

def wheel(data,filename,platform,out):
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        initial=digest_map(src);entries={n:read(src,n) for n in initial}
        metadata,=[n for n in entries if n.endswith(".dist-info/METADATA")]
        pre=metadata.removesuffix("METADATA");notice=pre+"licenses/NOTICE.md";record=pre+"RECORD"
        verify_record(entries,record)
        initial_meta=email.parser.BytesParser().parsebytes(entries[metadata])
        require("NOTICE.md" in initial_meta.get_all("License-File",[]) and "LICENSE.md" in initial_meta.get_all("License-File",[]),"root notices")
        require(b"## Corresponding source and relinking" not in entries[notice],"notice already modified")
        head,sep,body=entries[metadata].partition(b"\n\n")
        require(sep and b"Project-URL: Corresponding Source," not in head and b"Project-URL: Rebuild and Relink," not in head,"metadata boundary")
        entries[notice]+=SOURCE_NOTICE
        entries[metadata]=head+b"\nProject-URL: Corresponding Source, "+SOURCE_URL.encode()+b"\nProject-URL: Rebuild and Relink, "+GUIDE_URL.encode()+sep+body
        entries[record]=records(entries,record);verify_record(entries,record)
        finalmeta=email.parser.BytesParser().parsebytes(entries[metadata])
        require(finalmeta.get_all("License-File")==initial_meta.get_all("License-File") and finalmeta.get("License-Expression")==initial_meta.get("License-Expression"),"license declarations changed")
        dest=out/"wheels"/platform/filename;dest.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(dest,"w") as z:
            for i in src.infolist():
                z.writestr(i,b"" if i.is_dir() else entries[i.filename])
        with zipfile.ZipFile(dest) as z:
            final=digest_map(z);require(set(final)==set(initial),"wheel file inventory")
            changed={n for n in initial if initial[n]!=final[n]}
            require(changed=={metadata,notice,record},"unexpected changes "+str(changed))
            require(all((a.filename,a.external_attr,a.create_system)==(b.filename,b.external_attr,b.create_system) for a,b in zip(src.infolist(),z.infolist())),"wheel file modes changed")
            native={n:h for n,h in initial.items() if n.endswith((".so",".dylib",".dll",".pyd",".a",".wasm")) or "/wmc_tools/" in n or ".so." in n}
            require(native and all(final[n]==h for n,h in native.items()),"native bytes changed")
            verify_record({n:read(z,n) for n in final},record)
        return {"filename":filename,"platform":platform,"original_sha256":sha(data),"sha256":file_sha(dest),
            "changed_files":sorted(changed),"unchanged_files":len(initial)-3,"native_members":native,"license_file_count":len(initial_meta.get_all("License-File",[])),"metadata":metadata,"notice":notice}

def check_install(row,out):
    from pip._vendor.packaging.utils import parse_wheel_filename
    dest=out/"wheels"/row["platform"]/row["filename"]
    _,_,_,tags=parse_wheel_filename(dest.name);tag=sorted(tags,key=str)[0]
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"installed"
        cmd=[sys.executable,"-m","pip","install","--disable-pip-version-check","--no-index","--no-deps","--no-compile","--only-binary=:all:","--target",str(target),
             "--platform",tag.platform,"--implementation","cp","--python-version","3.11","--abi","abi3",str(dest)]
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=120)
        (out/(row["platform"]+"-install.log")).write_text(p.stdout+"\n"+p.stderr)
        require(p.returncode==0,"wheel install "+row["platform"]+" "+p.stderr)
        with zipfile.ZipFile(dest) as z:
            for n,h in digest_map(z).items():
                if n.endswith(".dist-info/RECORD"):continue
                require(".data/" not in n,"unexpected wheel data mapping")
                f=target/n
                require(f.is_file() and file_sha(f)==h,"installed payload "+n)
        require(SOURCE_URL in (target/row["metadata"]).read_text() and GUIDE_URL in (target/row["notice"]).read_text(),"installed source pointer")
    print("RECIPIENT_WHEEL_INSTALL_PASS",row["platform"],row["sha256"],"native",len(row["native_members"]),flush=True)

def main():
    inp,out=map(Path,sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
    for n,h in PINS.items():require(file_sha(inp/(n+".zip"))==h,"ZIP "+n)
    with zipfile.ZipFile(inp/"request.zip") as z:
        b=read(z,"v0.18.0-release-request-candidate.json");require(sha(b)==REQUEST,"original request")
        request=json.loads(b)
    require(request["engineering_tree"]==TREE and request["source_archive"]["sha256"]==SOURCE,"request source")
    with zipfile.ZipFile(inp/"inventory.zip") as z:inventory=json.loads(read(z,"third-party-manifest.json"))
    with zipfile.ZipFile(inp/"index.zip") as z:
        index=read(z,"source-relink-index.json");idx=json.loads(index)
    with zipfile.ZipFile(inp/"route.zip") as z:
        route=read(z,"external-relink-route.json");rr=json.loads(route)
        prep=read(z,"prepare_external_relink_sources.py")
    require(inventory["engineering_tree"]==TREE and idx["tree"]==TREE and rr["tree"]==TREE and rr["status"]=="EXTERNAL_LOCAL_CONFIGURE_PASS" and rr["source_sha256"]==SOURCE,"source route receipts")
    require(rr["source_only_notice_evidence"]["gpl2_full_text_candidates"],"GPLv2 full-text candidates absent")
    with zipfile.ZipFile(inp/"witness.zip") as z:
        witness=read(z,"external-modified-mpfr-witness.json");wr=json.loads(witness)
    require(wr["status"]=="EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS" and wr["tree"]==TREE and wr["source_sha256"]==SOURCE and set(wr["solver_observations"])=={"ganak","gpmc"} and all(x["marker"] and x["original_count"]==x["modified_count"] for x in wr["solver_observations"].values()) and wr["rebuilt_executables_distributed"] is False and wr["official_wheel_modified"] is False,"external runtime relink witness")
    rows={}
    with zipfile.ZipFile(inp/"binding.zip") as z:
        for filename,r in sorted(request["wheels"].items()):
            data=read(z,r["platform"]+"/"+filename);require(sha(data)==r["sha256"],"original admitted wheel")
            row=wheel(data,filename,r["platform"],out);check_install(row,out);rows[filename]=row
    guide=(
      "# QuPRS v0.18.0 — Corresponding source and recipient rebuild instructions\n\n"
      "Source archive: "+SOURCE_URL+"\n\nSHA256: "+SOURCE+"\n\n"
      "The original component-specific licenses remain in the supplied source trees and the binary distribution. "
      "The first-party MIT license does not alter the third-party terms. The source archive and this guide must remain "
      "available to recipients. The source-only files retain their original licenses; full GPLv2 texts are mapped in external-relink-route.json "
      "and original notices are retained inside the source archive.\n\n"
      "## Native source reconstruction\n\n"
      "Use Python 3.12 or newer. After verifying the above hash, run:\n\n"
      "    python prepare_external_relink_sources.py "+SOURCE_NAME+" NEW_OUTPUT\n\n"
      "The script verifies the archived exact source and reconstructs the nine upstream source trees, thirteen gitlinks, "
      "historical platform source inputs and local CMake dependency file. All moving FetchContent refs are disabled. "
      "It does not build executables or use network access.\n\n"
      "## Ganak recipient relink\n\n"
      "Build the desired (including user-modified) GMP/MPFR libraries and FLINT 3.2.0-rc1 in a writable prefix. "
      "Use the archived platform inputs and original upstream build recipes listed in source-relink-index.json. "
      "For Linux the original build used Ubuntu GMP 6.3.0+dfsg-2ubuntu6.1, MPFR 4.2.1-1build1.1, static zlib 1.3 "
      "(both historical distro source candidates are included; prior evidence favors ubuntu2.2) and GCC 13.3.0. "
      "For macOS use the platform's historical GMP/MPFR inputs and zlib 1.3.1 source. "
      "Compile static archives in the prefix; configure FLINT using the chosen GMP/MPFR prefix, retaining its original sources. "
      "Ensure PKG_CONFIG_PATH and CMAKE_PREFIX_PATH select the desired library prefix and check the generated linker command "
      "contains those static archives. On Linux:\n\n"
      "    export PKG_CONFIG_PATH=/absolute/prefix/lib/pkgconfig\n"
      "    cmake -S NEW_OUTPUT/solvers/ganak -B ganak-build -C NEW_OUTPUT/ganak-local-dependencies.cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DSTATIC_BINARY=ON -DENABLE_TESTING=OFF -DCMAKE_PREFIX_PATH=/absolute/prefix\n"
      "    cmake --build ganak-build --target ganak-bin --parallel\n"
      "    export QUPRS_GANAK_PATH=\"$PWD/ganak-build/ganak\"\n\n"
      "Use the same local source paths on macOS; omit full Linux static system linking (STATIC_BINARY=OFF). "
      "Original archived trees have no Git metadata; the rebuilt program may report a missing upstream Git hash. "
      "Do not forge that identity; QuPRS explicit executable override supports user-built versions with diagnostics.\n\n"
      "## GPMC recipient route\n\n"
      "The wheel ships GPMC with separately bundled GMP/GMPXX/MPFR libraries. To create a replacement executable, "
      "use the archived exact GPMC source, explicitly select the desired headers and libraries and build gpmc-bin:\n\n"
      "    cmake -S NEW_OUTPUT/solvers/gpmc -B gpmc-build -DCMAKE_BUILD_TYPE=Release -DGPMC_STATIC_BUILD=ON -DGPMC_GMP_INCLUDE_DIR=/absolute/prefix/include -DGPMC_GMPXX_INCLUDE_DIR=/absolute/prefix/include -DGPMC_MPFR_INCLUDE_DIR=/absolute/prefix/include -DGPMC_GMP_LIBRARY=/absolute/prefix/lib/libgmp.a -DGPMC_GMPXX_LIBRARY=/absolute/prefix/lib/libgmpxx.a -DGPMC_MPFR_LIBRARY=/absolute/prefix/lib/libmpfr.a\n"
      "    cmake --build gpmc-build --target gpmc-bin --parallel\n"
      "    export QUPRS_GPMC_PATH=\"$PWD/gpmc-build/gpmc\"\n\n"
      "For the native Rust extension use the nested native-source/REBUILD.md, locked Cargo vendor sources and "
      "the applicable platform library source inputs. The existing native witness covers Linux x64 vendored MPFR. "
      "Browser sources are supplied in the versioned Playground, including core workspace and lock-source supplement. "
      "The shared native archive is also the base for reconstructing the Browser core vendor directory.\n\n"
      "## Engineering evidence scope\n\n"
      "The supplied local source reconstruction and configure check succeeded. A Linux x64 test-only modified MPFR 4.2.1 witness with FLINT 3.2.0-rc1 rebuilt Ganak and GPMC, observed the runtime marker and matched the original WMC outputs. See external-modified-mpfr-witness.json. "
      "This is not a claim of historical byte-for-byte reproduction or an all-platform modified-library runtime test. "
      "The source and guide URLs are proposed immutable release locations; this candidate is not authorization to publish.\n"
    ).encode()
    side=out/GUIDE_NAME
    with zipfile.ZipFile(side,"w") as z:
        for n,b in sorted({"SOURCE_DELIVERY.md":guide,"RELINK.md":guide,"source-relink-index.json":index,
          "external-relink-route.json":route,"external-modified-mpfr-witness.json":witness,"prepare_external_relink_sources.py":prep}.items()):add(z,n,b)
    delivery={"source_url":SOURCE_URL,"source_sha256":SOURCE,"guide_url":GUIDE_URL,"guide_sha256":file_sha(side),
      "public_source_verified":False,"external_relink_witness_sha256":sha(witness)}
    inventory["delivery"]=delivery
    for row in rows.values():
        p=row["platform"];require(inventory["distributions"]["python_wheels"][p]["sha256"]==row["original_sha256"],"inventory original wheel")
        inventory["distributions"]["python_wheels"][p].update(original_sha256=row["original_sha256"],sha256=row["sha256"],
          changed_files=row["changed_files"],source_delivery=delivery)
    with zipfile.ZipFile(inp/"browser.zip") as z:
        br=json.loads(read(z,"browser-packaging-receipt.json"))
        site=read(z,"quprs-v0.18.0-browser-notice-source-candidate.zip")
    require(br["site_zip_sha256"]==sha(site)==SITE and br["engineering_tree"]==TREE,"browser candidate")
    with zipfile.ZipFile(io.BytesIO(site)) as z:
        original=digest_map(z);prefix,=[n.removesuffix("source-sha.txt") for n in original if PurePosixPath(n).name=="source-sha.txt"]
        require(read(z,prefix+"source-sha.txt").decode().strip()==REV and len(original)==303,"browser inventory")
        files={n:read(z,n) for n in original}
    def get(n):return files[prefix+n]
    def put(n,b):files[prefix+n]=b
    put("NOTICE.md",get("NOTICE.md")+SOURCE_NOTICE)
    put("SOURCE_DELIVERY.md",guide)
    put("third-party-manifest.json",encode(inventory))
    name="engines/sources/quprs-core/REBUILD.md"
    recipe=get(name).decode()
    require("that URL is pending admission" in recipe,"core rebuild placeholder")
    recipe=recipe.replace("that URL is pending admission","the proposed versioned source URL is "+SOURCE_URL)
    put(name,recipe.encode())
    put("THIRD_PARTY_NOTICES.md",get("THIRD_PARTY_NOTICES.md").replace(b"Shared native source delivery is still pending a durable public URL.",("Shared native source: "+SOURCE_URL+" (SHA256 "+SOURCE+").").encode())+b"\n"+SOURCE_NOTICE)
    provenance={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","engineering_tree":TREE,"source_revision":REV,
      "prior_site_zip_sha256":SITE,"delivery":delivery,"original_files":original,"publication_authorized":False}
    put("DISTRIBUTION_PROVENANCE.json",encode(provenance))
    changed={n for n in original if sha(files[n])!=original[n]}
    expected={prefix+n for n in ("NOTICE.md","SOURCE_DELIVERY.md","third-party-manifest.json",name,"THIRD_PARTY_NOTICES.md","DISTRIBUTION_PROVENANCE.json")}
    require(changed==expected and set(files)==set(original),"browser changes "+str(changed))
    finalsite=out/"quprs-v0.18.0-browser-delivery-candidate.zip"
    with zipfile.ZipFile(finalsite,"w") as z:
        for n,b in sorted(files.items()):add(z,n,b)
    with zipfile.ZipFile(finalsite) as z:
        final=digest_map(z);require(set(final)==set(original) and all(final[n]==h for n,h in original.items() if n not in changed),"browser byte replay")
    wasm={n:h for n,h in original.items() if n.endswith(".wasm")}
    require(len(wasm)==4 and all(final[n]==h for n,h in wasm.items()),"WASM bytes changed")
    result={"schema":1,"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":"0.18.0","engineering_tree":TREE,"request_sha256":REQUEST,
      "inputs":PINS,"delivery":delivery,"wheels":rows,"sdist":request["sdist"],
      "browser":{"name":finalsite.name,"sha256":file_sha(finalsite),"source_revision":REV,"file_count":len(final),
       "changed_files":sorted(changed),"unchanged_files":len(final)-len(changed),"file_hashes":final,"wasm":wasm},
      "scope":"metadata-only wheel repack and cross-platform install payload checks (not cross-platform native execution); source link staging only",
      "distribution_authorized":False,"publication_authorized":False,"third_party_rebuilds":0}
    (out/"final-delivery-candidate.json").write_bytes(encode(result))
    (out/"SHA256SUMS").write_text("\n".join([file_sha(side)+"  "+side.name,file_sha(finalsite)+"  "+finalsite.name]+[r["sha256"]+"  wheels/"+r["platform"]+"/"+r["filename"] for r in rows.values()])+"\n")
    print(result["status"],"wheels",len(rows),"site_files",len(final),"site_changed",len(changed),"WASM",len(wasm),"guide_sha256",file_sha(side),"browser_sha256",file_sha(finalsite),flush=True)

if __name__=="__main__":main()
