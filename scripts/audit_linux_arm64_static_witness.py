#!/usr/bin/env python3
"""Historical ARM64 static archive witness; no rebuild, no full identity claim."""
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from elftools.elf.sections import SymbolTableSection

TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"
WHEEL = "81349651ad4304893ac2714b7b29fad44e364266f566160a2a83a456a6fa4ebd"
VERSIONS = ["1:1.3.dfsg-3.1ubuntu2", "1:1.3.dfsg-3.1ubuntu2.2"]
SNAPSHOT = "20261009T220000Z"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, stderr=subprocess.STDOUT, timeout=240)


def witnesses(archive, target, work):
    """Match complete function bytes except conservatively masked relocation slots.
    Unique match within linked .text is required. Nonmatches are not absence proof.
    """
    names=run("ar","t",str(archive)).decode().splitlines()
    require(len(names)==len(set(names)), "duplicate archive member names")
    rows=[]
    for name in names:
        raw=run("ar","p",str(archive),name)
        if not raw.startswith(b"\x7fELF"):
            continue
        elf=ELFFile(io.BytesIO(raw))
        if elf["e_machine"]!="EM_AARCH64":
            continue
        relocs={}
        for sec in elf.iter_sections():
            if isinstance(sec, RelocationSection):
                relocs.setdefault(sec["sh_info"],[]).extend(x["r_offset"] for x in sec.iter_relocations())
        for table in elf.iter_sections():
            if not isinstance(table, SymbolTableSection):
                continue
            for sym in table.iter_symbols():
                idx=sym["st_shndx"]
                if not isinstance(idx,int) or sym["st_info"]["type"]!="STT_FUNC" or sym["st_size"]<96:
                    continue
                sec=elf.get_section(idx)
                if not sec["sh_flags"] & 4:
                    continue
                start,size=sym["st_value"],sym["st_size"]
                code=sec.data()[start:start+size]
                if len(code)!=size or size>65536:
                    continue
                mask=bytearray(b"\x01"*size)
                for off in relocs.get(idx,[]):
                    # Overmask up to eight bytes; do not assume relocation width.
                    for j in range(max(0,off-start),min(size,off-start+8)):
                        mask[j]=0
                chunks=[]
                for m in re.finditer(b"\x01+",mask):
                    chunks.append((m.start(),code[m.start():m.end()]))
                known=sum(len(x[1]) for x in chunks)
                if known<80 or known<size*0.6 or not chunks:
                    continue
                anchor,needle=max(chunks,key=lambda x:len(x[1]))
                if len(needle)<24:
                    continue
                positions=[]
                pos=target.find(needle)
                while pos>=0:
                    base=pos-anchor
                    if base>=0 and base+size<=len(target) and all(target[base+i:base+i+len(c)]==c for i,c in chunks):
                        positions.append(base)
                        if len(positions)>1:
                            break
                    pos=target.find(needle,pos+1)
                if len(positions)==1:
                    rows.append({"object":name,"symbol":sym.name,"function_size":size,
                                 "unmasked_bytes":known,"text_offset":positions[0],
                                 "masked_pattern_sha256":sha(bytes(mask)+bytes(c if mask[i] else 0 for i,c in enumerate(code)))})
    return rows


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    source=inp/"ubuntu"
    rec=json.loads((source/"ubuntu-source-receipt.json").read_text())
    require(rec["tree"]==TREE and rec["status"]=="HISTORICAL_UBUNTU_SOURCE_CANDIDATES_ONLY" and not rec["errors"],"source receipt mismatch")
    for n,h in rec["signed_index_files"].items():
        require(sha((source/"signed-indices"/n).read_bytes())==h,"signed index hash mismatch")
    wheel,=[p for p in (inp/"wheel").rglob("*.whl") if sha(p.read_bytes())==WHEEL]
    with zipfile.ZipFile(wheel) as z:
        members=[n for n in z.namelist() if "ganak" in n.lower() and not n.endswith("/") and z.read(n)[:4]==b"\x7fELF"]
        require(len(members)==1,"expected unique Ganak ELF")
        raw=z.read(members[0])
    elf=ELFFile(io.BytesIO(raw))
    require(elf["e_machine"]=="EM_AARCH64","wrong Ganak machine")
    text=elf.get_section_by_name(".text").data()
    result={"tree":TREE,"status":"STATIC_WITNESS_CANDIDATE_ONLY","distribution_authorized":False,
            "platform":"linux-arm64","ganak_member":members[0],"ganak_sha256":sha(raw),
            "ganak_text_sha256":sha(text),"source_notices":[],"packages":[],"errors":[],
            "limitations":["not full linked archive identity","macOS static linkage untested"]}
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        # Preserve original source receipt binding, but reuse x64 notice extraction.
        for row in rec["sources"]:
            folder=source/row["directory"]
            for name,h in row["files"].items():
                require(sha((folder/name).read_bytes())==h,"source archive digest mismatch")
        previous=inp/"x64"/"static-witness.json"
        prior=json.loads(previous.read_text())
        require(prior["tree"]==TREE and prior["platform"]=="linux-x64" and not prior["errors"],"x64 witness receipt mismatch")
        result["x64_witness_sha256"]=sha(previous.read_bytes())
        result["source_notices"]=prior["source_notices"]
        for row in result["source_notices"]:
            digest=row["sha256"]
            data=(inp/"x64"/"notices"/digest).read_bytes()
            require(sha(data)==digest,"prior notice hash mismatch")
            dest=out/"notices"/digest
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
        # Signed archives only: historical primary snapshot and current official ports.
        # Exact version + architecture required even for a current-index fallback.
        # Current-index success is not evidence of historical installed package state.
        routes=[("primary-snapshot",f"https://snapshot.ubuntu.com/ubuntu/{SNAPSHOT}/"),
                ("official-ports","https://ports.ubuntu.com/ubuntu-ports/")]
        pending=[("zlib1g-dev",v,"libz.a") for v in VERSIONS]+[("libc6-dev","2.39-0ubuntu8.9","libc.a")]
        result["routes"]=[]
        for route,url in routes:
            if not pending:
                break
            config=work/(route+".list")
            config.write_text("".join(f"deb [arch=arm64 signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] {url} {suite} main\n" for suite in ("noble","noble-updates","noble-security")))
            lists=work/(route+"-lists")
            lists.mkdir()
            opts=["-o","APT::Architecture=arm64","-o","APT::Architectures=arm64","-o",f"Dir::Etc::sourcelist={config}","-o","Dir::Etc::sourceparts=-","-o",f"Dir::State::lists={lists}",
                  "-o","Acquire::Check-Valid-Until="+("false" if route=="primary-snapshot" else "true"),"-o","Acquire::Retries=1","-o","Acquire::https::Timeout=30","-o","APT::Get::AllowUnauthenticated=false"]
            row={"route":route,"url":url,"errors":[],"signed_indices":{}}
            result["routes"].append(row)
            try:
                (out/(route+"-apt-update.log")).write_bytes(run("sudo","apt-get",*opts,"update","-o","APT::Update::Error-Mode=any"))
                for package,version,lib in pending[:]:
                    folder=work/(route+"-"+package+"-"+version.replace(":","_"))
                    folder.mkdir()
                    try:
                        spec=package+":arm64="+version
                        metadata=run("apt-cache",*opts,"show",spec).decode()
                        (out/(folder.name+".index.txt")).write_text(metadata)
                        expected={m.group(1) for m in re.finditer(r"^SHA256: ([a-f0-9]{64})$",metadata,re.M)}
                        require(bool(expected),"exact signed-index package hash absent")
                        (out/(folder.name+".log")).write_bytes(run("apt-get",*opts,"download",spec,cwd=folder))
                        deb,=folder.glob("*.deb")
                        require(sha(deb.read_bytes()) in expected,"signed-index package hash mismatch")
                        actual=run("dpkg-deb","-f",str(deb),"Version").decode().strip()
                        require(actual==version,"version mismatch")
                        require(run("dpkg-deb","-f",str(deb),"Architecture").decode().strip()=="arm64","package architecture mismatch")
                        unpack=folder/"unpacked"
                        run("dpkg-deb","-x",str(deb),str(unpack))
                        archive,=[p for p in unpack.rglob(lib) if p.is_file() and not p.is_symlink()]
                        rows=witnesses(archive,text,work)
                        result["packages"].append({"package":package,"version":version,"route":route,
                                                   "deb_sha256":sha(deb.read_bytes()),
                                                   "archive_sha256":sha(archive.read_bytes()),"matches":rows})
                        pending.remove((package,version,lib))
                        print("STATIC_WITNESS",package,version,len(rows),"route",route,flush=True)
                    except Exception as exc:
                        if isinstance(exc,subprocess.CalledProcessError):
                            (out/(folder.name+".failure.log")).write_bytes(exc.output or b"")
                            print((exc.output or b"").decode(errors="replace"),flush=True)
                        row["errors"].append({"package":package,"version":version,"error":str(exc)})
                        print("ROUTE_PACKAGE_UNAVAILABLE",route,package,version,str(exc),flush=True)
            except subprocess.CalledProcessError as exc:
                (out/(route+"-apt-failure.log")).write_bytes(exc.output or b"")
                print((exc.output or b"").decode(errors="replace"),flush=True)
                row["errors"].append({"stage":"apt-update","error":str(exc)})
            finally:
                for p in lists.glob("*InRelease"):
                    dest=out/(route+"-"+p.name)
                    shutil.copyfile(p,dest)
                    row["signed_indices"][dest.name]=sha(dest.read_bytes())
                subprocess.run(["sudo","rm","-rf",str(lists)],check=True)
        for package,version,lib in pending:
            result["errors"].append({"package":package,"version":version,"error":"exact signed-index package unavailable on both routes"})
    a=[x for x in result["packages"] if x["package"]=="zlib1g-dev"]
    if len(a)==2:
        keys=lambda row:{(x["symbol"],x["text_offset"],x["masked_pattern_sha256"]) for x in row["matches"]}
        result["zlib_candidate_exclusive_witness_counts"]=[len(keys(a[i])-keys(a[1-i])) for i in (0,1)]
    def distinguish(receipt):
        candidates=[x for x in receipt["packages"] if x["package"]=="zlib1g-dev"]
        require(len(candidates)==2,"expected two zlib candidates")
        key=lambda x:(x["symbol"],x["text_offset"],x["masked_pattern_sha256"])
        indexed=[{key(x):x for x in row["matches"]} for row in candidates]
        summary=[]
        for n,row in enumerate(candidates):
            exclusive=[indexed[n][k] for k in sorted(indexed[n].keys()-indexed[1-n].keys())]
            print("ZLIB_EXCLUSIVE",receipt["platform"],row["version"],len(exclusive),flush=True)
            for x in exclusive:
                print("ZLIB_EXCLUSIVE_WITNESS",receipt["platform"],row["version"],x["symbol"],x["text_offset"],x["function_size"],x["unmasked_bytes"],flush=True)
            summary.append({"version":row["version"],"exclusive":exclusive})
        return summary
    result["x64_discrimination"]=distinguish(prior)
    if len(a)==2:
        result["arm64_discrimination"]=distinguish(result)
    (out/"static-witness.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result["status"],"notice members",len(result["source_notices"]),flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
