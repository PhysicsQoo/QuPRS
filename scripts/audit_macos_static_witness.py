#!/usr/bin/env python3
"""MacOS static archive function witnesses, plus original bottle receipts/notices.

Diagnostic only: a static witness is not full linkage or redistribution approval.
"""
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from audit_macos_bottle_identity import BOTTLES, WHEELS, TREE, download, require, sha

CPU={"intel":0x01000007,"arm64":0x0100000C}
STATIC={"gmp":["libgmp.a","libgmpxx.a"],"mpfr":["libmpfr.a"]}
NOTICE=re.compile(r"^(licen[cs]e|copying|copyright|notice|authors)([._ -].*|$)",re.I)


def parse(data,platform):
    require(data[:4]==b"\xcf\xfa\xed\xfe","not thin 64-bit Mach-O")
    _,cpu,_,kind,ncmds,cmdsize,_,_=struct.unpack_from("<8I",data)
    require(cpu==CPU[platform] and 32+cmdsize<=len(data),"Mach-O architecture/header")
    sections=[]
    symtab=None
    pos=32
    for _ in range(ncmds):
        cmd,size=struct.unpack_from("<II",data,pos)
        require(size>=8 and pos+size<=32+cmdsize,"load command")
        if cmd==0x19:
            nsects,=struct.unpack_from("<I",data,pos+64)
            require(72+nsects*80<=size,"sections")
            for i in range(nsects):
                p=pos+72+i*80
                sect,seg=(data[p+j:p+j+16].split(b"\0",1)[0] for j in (0,16))
                addr,length,offset,_,rel,nrel,flags=struct.unpack_from("<QQ5I",data,p+32)
                sections.append((sect,seg,addr,length,offset,rel,nrel,flags))
        elif cmd==2:
            symtab=struct.unpack_from("<4I",data,pos+8)
        pos+=size
    require(pos==32+cmdsize,"load command total")
    candidates=[(i+1,s) for i,s in enumerate(sections) if s[:2]==(b"__text",b"__TEXT")]
    require(len(candidates)==1,"unique text section")
    index,(_,_,addr,length,offset,rel,nrel,_)=candidates[0]
    require(offset+length<=len(data),"text bounds")
    code=data[offset:offset+length]
    if kind!=1 or symtab is None:
        return code,[]
    symoff,nsyms,stroff,strsize=symtab
    require(symoff+16*nsyms<=len(data) and stroff+strsize<=len(data),"symbol bounds")
    strings=data[stroff:stroff+strsize]
    symbols={}
    for i in range(nsyms):
        strx,typ,sect,_,value=struct.unpack_from("<IBBHQ",data,symoff+i*16)
        if typ&0xe0 or typ&0x0e!=0x0e or sect!=index or not addr<=value<addr+length:
            continue
        name=strings[strx:].split(b"\0",1)[0].decode(errors="replace")
        if name and not name.startswith(("ltmp","Ltmp","LBB","Lfunc")):
            symbols.setdefault(value-addr,[]).append(name)
    require(rel+8*nrel<=len(data),"relocation bounds")
    offsets=[]
    for i in range(nrel):
        off,info=struct.unpack_from("<II",data,rel+8*i)
        if off&0x80000000:
            # Scattered relocations encode an offset in the low 24 bits.
            off &= 0xffffff
        offsets.append(off)
    starts=sorted(symbols)
    rows=[]
    for i,start in enumerate(starts):
        end=starts[i+1] if i+1<len(starts) else len(code)
        if end-start<96 or end-start>65536:
            continue
        # Ignore potential trailing alignment and use a bounded function prefix.
        stop=min(end-16,start+512)
        if stop-start<80:
            continue
        piece=code[start:stop]
        mask=bytearray(b"\x01"*len(piece))
        for off in offsets:
            for j in range(max(0,off-start),min(len(piece),off-start+8)):
                mask[j]=0
        chunks=[(m.start(),piece[m.start():m.end()]) for m in re.finditer(b"\x01+",mask)]
        known=sum(len(c) for _,c in chunks)
        if known>=80 and known>=len(piece)*0.6:
            rows.append((symbols[start],piece,mask,chunks,known))
    return code,rows


def witness(archive,target,platform):
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"library.a"
        path.write_bytes(archive)
        members=subprocess.check_output(["ar","t",str(path)],text=True).splitlines()
        require(len(members)==len(set(members)),"duplicate archive members")
        for member in members:
            data=subprocess.check_output(["ar","p",str(path),member])
            if not data.startswith(b"\xcf\xfa\xed\xfe"):
                continue
            _,functions=parse(data,platform)
            for names,code,mask,chunks,known in functions:
                anchor,needle=max(chunks,key=lambda x:len(x[1]))
                if len(needle)<24:
                    continue
                matches=[]
                pos=target.find(needle)
                while pos>=0:
                    base=pos-anchor
                    if base>=0 and base+len(code)<=len(target) and all(target[base+i:base+i+len(c)]==c for i,c in chunks):
                        matches.append(base)
                        if len(matches)>1:
                            break
                    pos=target.find(needle,pos+1)
                if len(matches)==1:
                    rows.append({"member":member,"symbols":names,"offset":matches[0],
                                 "prefix_bytes":len(code),"unmasked_bytes":known,
                                 "pattern_sha256":sha(bytes(mask)+bytes(c if mask[i] else 0 for i,c in enumerate(code)))})
    return rows


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    prior=json.loads((inp/"prior/macos-bottle-receipt.json").read_text())
    require(prior["tree"]==TREE and prior["status"]=="MACOS_DYNAMIC_BOTTLE_IDENTITY_PASS","prior receipt mismatch")
    result={"tree":TREE,"status":"MACOS_STATIC_WITNESS_CANDIDATE_ONLY","distribution_authorized":False,
            "rows":[],"notices":[],"errors":[],"limitations":["function-prefix witnesses only","macOS zlib and FLINT static linkage rely on separate source/build evidence"]}
    for platform,packages in BOTTLES.items():
        wheel,=[p for p in (inp/platform).rglob("*.whl") if sha(p.read_bytes())==WHEELS[platform]]
        with zipfile.ZipFile(wheel) as z:
            members=[n for n in z.namelist() if "ganak" in n.lower() and not n.endswith("/") and z.read(n)[:4]==b"\xcf\xfa\xed\xfe"]
            require(len(members)==1,"unique Ganak Mach-O")
            raw=z.read(members[0])
            target,_=parse(raw,platform)
        for package,digests in packages.items():
            for digest in digests:
                try:
                    data=download(package,digest)
                    with tarfile.open(fileobj=io.BytesIO(data),mode="r:*") as tf:
                        files=tf.getmembers()
                        for m in files:
                            if not m.isfile() or not (NOTICE.match(Path(m.name).name) or Path(m.name).name=="INSTALL_RECEIPT.json"):
                                continue
                            require(m.size<=8*1024*1024,"oversize bottle notice")
                            content=tf.extractfile(m).read()
                            h=sha(content)
                            path=out/"bottle-notices"/h
                            path.parent.mkdir(exist_ok=True)
                            path.write_bytes(content)
                            result["notices"].append({"platform":platform,"package":package,"bottle":digest,"member":m.name,"sha256":h})
                        for lib in STATIC[package]:
                            m,=[m for m in files if m.isfile() and m.name.endswith("/lib/"+lib)]
                            archive=tf.extractfile(m).read()
                            matches=witness(archive,target,platform)
                            result["rows"].append({"platform":platform,"package":package,"bottle":digest,"library":lib,
                                                   "archive_sha256":sha(archive),"ganak_sha256":sha(raw),"matches":matches})
                            print("MACOS_STATIC_WITNESS",platform,package,lib,digest,len(matches),flush=True)
                except Exception as exc:
                    result["errors"].append({"platform":platform,"package":package,"bottle":digest,"error":str(exc)})
                    print("MACOS_STATIC_INCOMPLETE",platform,package,digest,str(exc),flush=True)
    (out/"macos-static-witness.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result["status"],"notice members",len(result["notices"]),flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
