#!/usr/bin/env python3
"""One Linux x64 recipient modified-library relink witness. Never ship test binaries."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from prepare_external_relink_sources import prepare,require,file_sha,sha,TREE,SOURCE

PINS={"source":"d8a9e15ead218fc51239fd69444b88f10128ab34f5ab56948727bc491f8e79a0",
 "binding":"16afd1126a63bcd9e8fa75f074260d2f546566bb4658361f5ab899dd9938e1d3",
 "route":"cf7fb16ec5c85114008cf7f6181c050dc90da85830e28ab0fecca450a46ff9c1"}
MARKER=b"QUPRS_TEST_ONLY_EXTERNAL_MPFR_RELINK"
ORIG_GANAK="934a79a3db2f5b3928ce89edde20837f652e4679b099320ac71c198699c709dd"

def run(args,log,env,cwd=None,timeout=700):
    print("RUN",log.name,flush=True)
    with log.open("wb") as f:
        p=subprocess.run([str(x) for x in args],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
    print("EXIT",log.name,p.returncode,flush=True)
    if p.returncode:
        print(log.read_bytes()[-12000:].decode(errors="replace"),flush=True)
        raise ValueError("failed "+log.name)

def counts(path,solver,fixture,expected_marker,out,label,env):
    args=["--mode=6"] if solver=="ganak" else ["-mode=1"]
    p=subprocess.run([str(path),*args,str(fixture)],env=env,capture_output=True,timeout=30)
    (out/(label+".stdout.log")).write_bytes(p.stdout)
    (out/(label+".stderr.log")).write_bytes(p.stderr)
    require(p.returncode==0,"solver exit "+label+" "+str(p.returncode))
    require((MARKER in p.stderr)==expected_marker,"modified library runtime marker "+label)
    lines=[l.strip() for l in p.stdout.decode(errors="replace").splitlines() if re.match(r"^(s\s|c\s+(?:s\s+)?(?:exact|wmc|count|weighted))",l.strip(),re.I)]
    require(lines,"missing count/status "+label)
    print("SOLVER_OUTPUT",label,lines[:12],flush=True)
    return lines

def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
    for n,h in PINS.items():require(file_sha(inp/(n+".zip"))==h,"input digest "+n)
    with zipfile.ZipFile(inp/"route.zip") as z:
        route=json.loads(z.read("external-relink-route.json"))
    require(route["status"]=="EXTERNAL_LOCAL_CONFIGURE_PASS" and route["tree"]==TREE and route["source_sha256"]==SOURCE,"recipient route")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp);archive=work/"source.tar.gz"
        with zipfile.ZipFile(inp/"source.zip") as z:
            with z.open("quprs-v0.18.0-source-only-candidate.tar.gz") as src,archive.open("wb") as dst:shutil.copyfileobj(src,dst)
        dest=work/"recipient";prepare(archive,dest)
        prefix=work/"modified-prefix";prefix.mkdir()
        env=os.environ.copy();env["GIT_ALLOW_PROTOCOL"]="file";env["PKG_CONFIG_PATH"]=str(prefix/"lib/pkgconfig")
        env["CMAKE_PREFIX_PATH"]=str(prefix);env["LC_ALL"]="C";jobs=str(min(8,len(os.sched_getaffinity(0))))
        lib=dest/"library-inputs";dsc,=list((lib/"ubuntu/ubuntu-mpfr4").glob("*.dsc"))
        mpfr=work/"mpfr";run(["dpkg-source","--no-check","-x",dsc,mpfr],out/"mpfr-source.log",env,timeout=120)
        target=mpfr/"src/init2.c";original=target.read_bytes()
        pattern=rb"(\bmpfr_init2\s*\([^)]*\)\s*\{)"
        modified,n=re.subn(pattern,lambda m:m.group(1)+b'\n  fputs ("'+MARKER+b'\\n", stderr);',original,count=1)
        require(n==1 and MARKER not in original,"unique MPFR source marker")
        target.write_bytes(b"#include <stdio.h>\n"+modified)
        run(["./configure","--prefix="+str(prefix),"--disable-shared","--enable-static","--with-pic"],out/"mpfr-configure.log",env,mpfr)
        run(["make","-j"+jobs],out/"mpfr-build.log",env,mpfr)
        run(["make","install"],out/"mpfr-install.log",env,mpfr)
        libmpfr=prefix/"lib/libmpfr.a";require(libmpfr.is_file() and MARKER in libmpfr.read_bytes(),"marker in static MPFR")
        flintarchive=lib/"external/flint-3.2.0-rc1.tar.gz"
        require(file_sha(flintarchive)=="56a72af2a46434650c93d39728e0260352a4dc88ab9a29210c2582e184262b19","FLINT source")
        with tarfile.open(flintarchive) as t:t.extractall(work,filter="data")
        flint=work/"flint-3.2.0-rc1"
        run(["./configure","--prefix="+str(prefix),"--enable-static","--disable-shared","--with-mpfr="+str(prefix)],out/"flint-configure.log",env,flint)
        run(["make","-j"+jobs],out/"flint-build.log",env,flint)
        run(["make","install"],out/"flint-install.log",env,flint)
        require((prefix/"lib/libflint.a").is_file(),"static FLINT")
        s=dest/"solvers";gb=work/"ganak-build";pb=work/"gpmc-build"
        run(["cmake","-S",s/"ganak","-B",gb,"-G","Ninja","-C",dest/"ganak-local-dependencies.cmake",
             "-DCMAKE_BUILD_TYPE=Release","-DBUILD_SHARED_LIBS=OFF","-DSTATIC_BINARY=ON","-DENABLE_TESTING=OFF",
             "-DBUILD_PYTHON_EXTENSION=OFF","-DCMAKE_PREFIX_PATH="+str(prefix)],out/"ganak-configure.log",env)
        ninja=(gb/"build.ninja").read_text()
        require(str(libmpfr) in ninja and str(prefix/"lib/libflint.a") in ninja,"modified MPFR/FLINT not selected by Ganak")
        run(["cmake","--build",gb,"--target","ganak-bin","--parallel",jobs],out/"ganak-build.log",env)
        run(["cmake","-S",s/"gpmc","-B",pb,"-G","Ninja","-DCMAKE_BUILD_TYPE=Release","-DGPMC_STATIC_BUILD=ON",
             "-DGPMC_MPFR_INCLUDE_DIR="+str(prefix/"include"),"-DGPMC_MPFR_LIBRARY="+str(libmpfr)],out/"gpmc-configure.log",env)
        require(str(libmpfr) in (pb/"build.ninja").read_text(),"modified MPFR not selected by GPMC")
        run(["cmake","--build",pb,"--target","gpmc-bin","--parallel",jobs],out/"gpmc-build.log",env)
        changed={"ganak":gb/"ganak","gpmc":pb/"gpmc"}
        require(all(p.is_file() and MARKER in p.read_bytes() for p in changed.values()),"modified library marker in each executable")
        original_wheel=work/"wheel"
        with zipfile.ZipFile(inp/"binding.zip") as z:
            m=json.loads(z.read("versioned-binding.json"));row,=[r for r in m["wheels"] if r["platform"]=="linux-x64"]
            n,=[n for n in z.namelist() if n.startswith("linux-x64/") and n.endswith(".whl")]
            w=z.read(n);require(sha(w)==row["staged_wheel_sha256"],"original wheel")
        with zipfile.ZipFile(io.BytesIO(w)) as z:z.extractall(original_wheel)
        orig={}
        for solver in ("ganak","gpmc"):
            p,=[x for x in original_wheel.rglob(solver) if x.is_file() and x.parent.name=="wmc_tools"]
            p.chmod(0o755);require(MARKER not in p.read_bytes(),"original modified")
            orig[solver]=p
        require(file_sha(orig["ganak"])==ORIG_GANAK,"original official Ganak SHA")
        observations={}
        for solver in changed:
            fixture=work/(solver+".cnf")
            weights="c p weight 1 0.0 + 1.0i 0\nc p weight -1 1.0 + 0.0i 0\n" if solver=="ganak" else "c p weight 1 0.0 1.0 0\nc p weight -1 1.0 0.0 0\n"
            fixture.write_text("p cnf 1 1\nc t wmc\n"+weights+"1 0\n")
            a=counts(orig[solver],solver,fixture,False,out,solver+"-original",env)
            b=counts(changed[solver],solver,fixture,True,out,solver+"-modified",env)
            # Exact reported count line is the numerical observation, not timing/status noise.
            af=[x for x in a if re.match(r"^c\s+s\s+exact",x,re.I)]
            bf=[x for x in b if re.match(r"^c\s+s\s+exact",x,re.I)]
            require(af and af==bf,"reported complex count differs "+solver+" "+str((a,b)))
            observations[solver]={"original_sha256":file_sha(orig[solver]),"modified_sha256":file_sha(changed[solver]),"original_count":af,"modified_count":bf,"marker":True}
        result={"schema":1,"status":"EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS","tree":TREE,"source_sha256":SOURCE,
         "scope":"Linux x64 source-rebuild recipient witness with modified Ubuntu MPFR 4.2.1 and FLINT 3.2.0-rc1; current host system libraries, not historical byte reproduction or macOS/ARM64 witness",
         "modified_source_original_sha256":sha(original),"modified_source_sha256":file_sha(target),"modified_mpfr_sha256":file_sha(libmpfr),
         "solver_observations":observations,"rebuilt_executables_distributed":False,"official_wheel_modified":False,"distribution_authorized":False}
        (out/"external-modified-mpfr-witness.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
        print(result["status"],list(observations),flush=True)

if __name__=="__main__":main()
