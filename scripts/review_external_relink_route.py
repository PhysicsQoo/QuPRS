#!/usr/bin/env python3
"""Verify recipient source unpack and CMake configure only, not relink approval."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from prepare_external_relink_sources import prepare, require, file_sha, sha, SOURCE, TREE

SOURCE_ZIP="d8a9e15ead218fc51239fd69444b88f10128ab34f5ab56948727bc491f8e79a0"
INDEX_ZIP="ee2ab0c0285ce8f766d388675c010e53a93c6f1263ae4e786fca26b9f04665ad"

def run(argv,log,env):
    p=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env,timeout=180)
    log.write_text(p.stdout)
    print(log.name,p.returncode,flush=True)
    if p.returncode: print(p.stdout[-9000:],flush=True)
    return p.returncode

def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
    require(file_sha(inp/"source.zip")==SOURCE_ZIP and file_sha(inp/"index.zip")==INDEX_ZIP,"input ZIP identity")
    with zipfile.ZipFile(inp/"index.zip") as z:
        idx=json.loads(z.read("source-relink-index.json"))
    require(idx["tree"]==TREE and idx["source_archive_sha256"]==SOURCE,"index identity")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);archive=root/"source.tar.gz"
        with zipfile.ZipFile(inp/"source.zip") as z:
            with z.open("quprs-v0.18.0-source-only-candidate.tar.gz") as src,archive.open("wb") as dst:shutil.copyfileobj(src,dst)
        dest=root/"recipient"
        info=prepare(archive,dest)
        s=dest/"solvers"
        # Exact source archive GPL script and Eigen notice are retained, not assumed linked.
        arjun=s/"arjun/scripts/license_check/licensecheck.pl"
        minpack=s/"sbva/eigen-3.4.0/unsupported/Eigen/src/LevenbergMarquardt/CopyrightMINPACK.txt"
        require(file_sha(arjun)=="110a92b7b1b5c9d0e97325edac5b16a3f60a630b387986872fd4ece54f7c7b0f","Arjun source-only notice")
        require(file_sha(minpack)=="8887036b1039e299ebcc8b95a73ea1538df548393fb8462361c80bea605a4fbe","Eigen source notice")
        gpl2=[]
        for p in sorted((dest/"notices").iterdir()):
            b=p.read_bytes()
            if b"GNU GENERAL PUBLIC LICENSE" in b and b"Version 2, June 1991" in b and b"NO WARRANTY" in b:
                gpl2.append(p.name)
        # No compile/relink of solver targets; CMake may run compiler feature probes.
        # Disable network protocols for all child Git operations; local FetchContent sources only.
        env=os.environ.copy();env["GIT_ALLOW_PROTOCOL"]="file"
        env["CMAKE_BUILD_PARALLEL_LEVEL"]="2"
        ganak=["cmake","-S",str(s/"ganak"),"-B",str(root/"ganak-config"),"-G","Ninja",
          "-C",str(dest/info["local_cmake"]),"-DCMAKE_BUILD_TYPE=Release","-DBUILD_SHARED_LIBS=OFF",
          "-DSTATIC_BINARY=ON","-DENABLE_TESTING=OFF","-DBUILD_PYTHON_EXTENSION=OFF","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
        gpmc=["cmake","-S",str(s/"gpmc"),"-B",str(root/"gpmc-config"),"-G","Ninja",
          "-DCMAKE_BUILD_TYPE=Release","-DGPMC_STATIC_BUILD=ON"]
        codes={"ganak":run(ganak,out/"ganak-configure.log",env),"gpmc":run(gpmc,out/"gpmc-configure.log",env)}
        versions={}
        for name in ("gmp","mpfr","flint","zlib"):
            p=subprocess.run(["pkg-config","--modversion",name],capture_output=True,text=True)
            versions[name]=p.stdout.strip() if p.returncode==0 else None
        actual={}
        for name in ("ganak","gpmc"):
            p=root/(name+"-config")/"build.ninja"
            if p.exists():
                t=p.read_text()
                actual[name]={"link_library_lines":[l.strip() for l in t.splitlines() if l.strip().startswith("LINK_LIBRARIES =") and ("libgmp" in l or "libmpfr" in l)][:16]}
                require(not any(x in t for x in ("git clone https://","git fetch https://")),"unexpected network fallback")
        result={"schema":1,"status":"EXTERNAL_LOCAL_CONFIGURE_PASS" if not any(codes.values()) else "EXTERNAL_LOCAL_CONFIGURE_HOLD",
          "tree":TREE,"source_sha256":SOURCE,"reconstruction":info,"configure_exit_codes":codes,"configure_libraries":versions,
          "source_only_notice_evidence":{"arjun_gpl_script_sha256":file_sha(arjun),"eigen_minpack_sha256":file_sha(minpack),"gpl2_full_text_candidates":gpl2},
          "generated_linkage":actual,"scope":"local source layout and configure using current runner development libraries; not historical exact-link or modified-library executable witness",
          "third_party_solver_builds":0,"third_party_executables_modified":False,"distribution_authorized":False,"publication_authorized":False}
        (out/"external-relink-route.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
        shutil.copyfile(Path(__file__).with_name("prepare_external_relink_sources.py"),out/"prepare_external_relink_sources.py")
        print(result["status"],codes,"configure_libraries",versions,"GPL2_full_text_candidates",len(gpl2),flush=True)
        require(not any(codes.values()),"offline CMake configure failed")

if __name__=="__main__":main()
