"""Add pinned Emscripten runtime notices, no recompilation or publication."""
import io,json,hashlib,sys,zipfile,tarfile
from pathlib import Path
from urllib.request import urlopen
from stage_final_distribution_delivery import add,encode,require,sha,file_sha
REV="7a5d93b50f6a3a35e85a0d2fc9e667b8498e6aed"
PIN={
"LICENSE":"70cabe388d27da221bd769c50b427a35354f4f1d",
"AUTHORS":"3baa0068ef86b883b508aa55f6d671ed507eda3e",
"system/lib/compiler-rt/LICENSE.TXT":"5a79a1b9d5cb0af9a779751f07033e44ca3b14d8",
"system/lib/libc/musl/COPYRIGHT":"c1628e9ac84f927fe791124ec172fb61c760bb9b",
"system/lib/libcxx/LICENSE.TXT":"e159d283443f92ac78b964d2bccebe8f95d5d445",
"system/lib/libcxxabi/LICENSE.TXT":"b75c0441bcd5be32b5a07e2a1ffc7e67b6d99f16",
"system/lib/libunwind/LICENSE.TXT":"1e3120621caeb62648745a42f7a9a25d1e2731ab",
"system/lib/llvm-libc/LICENSE.TXT":"24806ab4c9eb291db4d28e159901f7a0901b9fd1",
"system/lib/mimalloc/LICENSE":"670b668a0c928e5c29439d6dbf43091ed8932f56",
"tools/ports/zlib.py":"18e1c9e253ced30b3daae8a6562c30cdacfa1fdc",
"tools/ports/zlib/zconf.h":"77398c11a1e2c5cd2262559cc4c9d033d56b22eb"}
def get(url):
    with urlopen(url,timeout=60) as r:return r.read()
def main():
    inp,out=map(Path,sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
    require(file_sha(inp)=="b39c69a239c6a71240d0773fcf0adc0535c7b481cd9b71f25e858a9dc6891918","prior artifact")
    with zipfile.ZipFile(inp) as z:
        for n in z.namelist():
            require(not n.startswith("/") and ".." not in Path(n).parts,"unsafe member")
            if not n.endswith("/"):
                p=out/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(n))
    receipt=out/"final-delivery-candidate.json"
    require(file_sha(receipt)=="929a0c6c981c8d9a837870e5b8447271df7ca6bcb585b108e2c364361a951800","prior receipt")
    d=json.loads(receipt.read_bytes());site=out/d["browser"]["name"]
    require(file_sha(site)==d["browser"]["sha256"],"prior site")
    prior_site=file_sha(site)
    with zipfile.ZipFile(site) as z:files={n:z.read(n) for n in z.namelist() if not n.endswith("/")}
    orig={n:sha(b) for n,b in files.items()};require(orig==d["browser"]["file_hashes"],"prior inventory")
    prefix,=[n.removesuffix("source-sha.txt") for n in orig if n.endswith("source-sha.txt")]
    new={}
    for p,h in PIN.items():
        b=get("https://raw.githubusercontent.com/emscripten-core/emscripten/"+REV+"/"+p)
        require(hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==h,"upstream blob "+p)
        dest=("engines/sources/" if p.startswith("tools/") else "licenses/")+"emscripten-4.0.23/"+p
        new[dest]=b
    url="https://github.com/madler/zlib/archive/refs/tags/v1.3.1.tar.gz"
    b=get(url)
    import re
    recipe=new["engines/sources/emscripten-4.0.23/tools/ports/zlib.py"].decode()
    expected,=re.findall(r"[a-f0-9]{128}",recipe)
    require(hashlib.sha512(b).hexdigest()==expected,"pinned port zlib source")
    new["engines/sources/emscripten-4.0.23/zlib-1.3.1.tar.gz"]=b
    with tarfile.open(fileobj=io.BytesIO(b),mode="r:gz") as t:
        new["licenses/emscripten-4.0.23/zlib/LICENSE"]=t.extractfile("zlib-1.3.1/LICENSE").read()
    manifest={"emscripten":"4.0.23","revision":REV,"scope":"GPMC/Phase browser runtime notices; conservative runtime candidates, not assertion of each component linked","upstream_blobs":PIN,"zlib_port_url":url,"zlib_port_sha512":expected,"files":{n:sha(b) for n,b in new.items()}}
    new["emscripten-runtime-notices.json"]=encode(manifest)
    notice=b"\n\n## Emscripten browser runtime\n\nGPMC/Phase use Emscripten 4.0.23. Original MIT/NCSA, musl, LLVM-family runtime and zlib port notices are included in licenses/emscripten-4.0.23/. The conservative notice inventory does not assert that every candidate is linked. See emscripten-runtime-notices.json for exact upstream identities, and engines/sources/emscripten-4.0.23/ for the pinned zlib port source and recipe. Original compiler source: https://github.com/emscripten-core/emscripten/tree/"+REV.encode()+b".\n"
    for n in ("NOTICE.md","THIRD_PARTY_NOTICES.md"):files[prefix+n]+=notice
    n=prefix+"third-party-manifest.json";m=json.loads(files[n]);m["emscripten_runtime"]=manifest;files[n]=encode(m)
    n=prefix+"DISTRIBUTION_PROVENANCE.json";m=json.loads(files[n]);m["emscripten_notice_addendum"]={"prior_site_sha256":prior_site,"added":manifest["files"]};files[n]=encode(m)
    require(not (set(prefix+n for n in new)&set(orig)),"addition collision")
    files.update({prefix+n:b for n,b in new.items()})
    final={n:sha(b) for n,b in files.items()}
    changed={n for n in orig if orig[n]!=final[n]}
    require(changed=={prefix+n for n in ("NOTICE.md","THIRD_PARTY_NOTICES.md","third-party-manifest.json","DISTRIBUTION_PROVENANCE.json")},"unexpected changed files")
    require(all(final[n]==h for n,h in d["browser"]["wasm"].items()),"WASM bytes changed")
    with zipfile.ZipFile(site,"w") as z:
        for n,b in sorted(files.items()):add(z,n,b)
    d["browser"].update(sha256=file_sha(site),file_count=len(final),file_hashes=final,emscripten_runtime=manifest,changed_files=sorted(set(d["browser"]["changed_files"])|changed),added_files=sorted(prefix+n for n in new))
    d["browser"]["unchanged_files"]=len(orig)-len(d["browser"]["changed_files"])
    d["inputs"]["prior_final_delivery"]=file_sha(inp)
    receipt.write_bytes(encode(d))
    sums=out/"SHA256SUMS"
    sums.write_text("\n".join(file_sha(out/n)+"  "+str(n) for n in [Path(d["browser"]["name"]),Path("quprs-v0.18.0-source-delivery.zip")]+[Path("wheels")/r["platform"]/r["filename"] for r in d["wheels"].values()])+"\n")
    for r in d["wheels"].values():require(file_sha(out/"wheels"/r["platform"]/r["filename"])==r["sha256"],"wheel changed")
    print("EMSCRIPTEN_NOTICE_ADDENDUM_PASS",len(new),"site_files",len(final),"browser_sha256",file_sha(site),"receipt_sha256",file_sha(receipt),flush=True)
if __name__=="__main__":main()
