#!/usr/bin/env python3
"""Compare sealed macOS wheel Mach-O members against pinned historical bottles.
No code execution or compilation. Dynamic-library match does not prove static linkage.
"""
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import zipfile

TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"
WHEELS = {
    "intel": "f0e9315162f70093c894af13162bfe5e56fb8792241b1bdec63bbbdcea5d98c0",
    "arm64": "5380c061da4fb8e413fa0fe8d1d1a7ec3587f4d0198807a5a8d979beda8a62f7",
}
# Candidate hashes from pinned formula blobs as of historical runner-image dates.
BOTTLES = {
    "intel": {
        "gmp": ["d1192da68b2618652f4be0dd9f56b18d2d276481440ae241ce9cc17be0450e07",
                "e8410d92339535174e9f4a5eccc403301b70c7287f2f9a87f064a9aa2e21b54b"],
        "mpfr": ["ba4a1b8388386e6618de7c7e27199ae8de473373330f5773e2095567a71d76fd",
                 "d0d63cabde366839e9140f92451c7e53f7a89d1986d1903bc9851f6122916213"],
    },
    "arm64": {
        "gmp": ["b30bf31c50c294e0981d2a7cb4c149e9c43f50f3cf4f7f552c3dcf9da66b95b5",
                "6683d73d6677d28e1e8d1b92d6ebfbc068c1d33e19b79114a22a648a99ba5991"],
        "mpfr": ["ed822b7e77645d7c17abb3ee9cc2b2a82a4d0f003acc7615b5df6226031479b2"],
    },
}
LIBS = {"gmp": ["libgmp.10.dylib", "libgmpxx.4.dylib"], "mpfr": ["libmpfr.6.dylib"]}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def macho(data, platform):
    # The admitted wheels and platform bottles are expected to contain thin 64-bit Mach-O.
    require(data[:4] == b"\xcf\xfa\xed\xfe", "not thin little-endian Mach-O 64")
    _, cpu, subtype, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<8I", data)
    require(cpu == {"intel": 0x01000007, "arm64": 0x0100000C}[platform], "CPU mismatch")
    require(32 + sizeofcmds <= len(data), "invalid commands")
    pos = 32
    uuids, sections = [], {}
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, pos)
        require(size >= 8 and pos + size <= 32 + sizeofcmds, "invalid command length")
        if cmd == 0x1B:
            require(size == 24, "invalid UUID command")
            uuids.append(data[pos+8:pos+24].hex())
        if cmd == 0x19:
            require(size >= 72, "invalid segment")
            nsects, = struct.unpack_from("<I", data, pos+64)
            require(72 + nsects*80 <= size, "invalid section count")
            for i in range(nsects):
                s = pos+72+i*80
                sect, seg = (data[s+j:s+j+16].split(b"\0",1)[0].decode("ascii") for j in (0,16))
                _, length, offset = struct.unpack_from("<QQI", data, s+32)
                if seg == "__TEXT" and sect == "__text":
                    require(offset+length <= len(data) and length > 0, "invalid text")
                    require(sect not in sections, "duplicate text")
                    sections[sect] = {"sha256": sha(data[offset:offset+length]), "size": length}
        pos += size
    require(pos == 32+sizeofcmds and len(uuids)==1 and "__text" in sections, "incomplete identity")
    return {"cpu": cpu, "subtype": subtype, "uuid": uuids[0], "sections": sections}


def download(package, digest):
    token = json.loads(subprocess.check_output(["curl","-fsSL","--max-time","30",
        "https://ghcr.io/token?service=ghcr.io&scope=repository:homebrew/core/"+package+":pull"]))["token"]
    data = subprocess.check_output(["curl","-fsSL","--retry","1","--max-time","60",
        "-H","Authorization: Bearer "+token,
        "https://ghcr.io/v2/homebrew/core/"+package+"/blobs/sha256:"+digest])
    require(sha(data)==digest, "bottle digest mismatch")
    return data


def main():
    inputs, out = (Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    result = {"tree": TREE, "status": "MACOS_BOTTLE_CANDIDATES_INCOMPLETE", "distribution_authorized": False,
              "rows": [], "errors": [], "static_linkage_verified": False}
    for platform, packages in BOTTLES.items():
        wheels = [p for p in (inputs/platform).rglob("*.whl") if sha(p.read_bytes())==WHEELS[platform]]
        require(len(wheels)==1, "exact wheel not found: "+platform)
        with zipfile.ZipFile(wheels[0]) as z:
            for package, digests in packages.items():
                expected = {}
                for lib in LIBS[package]:
                    member, = [n for n in z.namelist() if n.endswith("/.dylibs/"+lib)]
                    data=z.read(member)
                    expected[lib]={"member":member,"sha256":sha(data),"identity":macho(data,platform)}
                matches = []
                for digest in digests:
                    try:
                        data=download(package,digest)
                        actual={}
                        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
                            for lib in LIBS[package]:
                                # Real file in bottle; symlink aliases are not identity evidence.
                                candidates=[m for m in tf.getmembers() if m.isfile() and m.name.endswith("/lib/"+lib)]
                                if not candidates:
                                    # Bottle often stores real versioned file (libgmp.10.5.0.dylib).
                                    prefix=lib.removesuffix(".dylib")+"."
                                    candidates=[m for m in tf.getmembers() if m.isfile() and "/lib/" in m.name and Path(m.name).name.startswith(prefix) and m.name.endswith(".dylib")]
                                require(len(candidates)==1, "ambiguous bottle library: "+lib)
                                f=tf.extractfile(candidates[0])
                                raw=f.read()
                                actual[lib]={"member":candidates[0].name,"sha256":sha(raw),"identity":macho(raw,platform)}
                        match=all(actual[lib]["identity"]==expected[lib]["identity"] for lib in expected)
                        result["rows"].append({"platform":platform,"package":package,"bottle_sha256":digest,
                                               "wheel_members":expected,"bottle_members":actual,"match":match})
                        print("BOTTLE_MATCH" if match else "BOTTLE_MISMATCH",platform,package,digest,flush=True)
                        if match:
                            matches.append(digest)
                    except Exception as exc:
                        result["errors"].append({"platform":platform,"package":package,"digest":digest,"error":str(exc)})
                        print("BOTTLE_UNAVAILABLE",platform,package,digest,str(exc),flush=True)
                if len(matches)!=1:
                    print("IDENTITY_UNRESOLVED",platform,package,len(matches),flush=True)
    groups={(r["platform"],r["package"]) for r in result["rows"] if r["match"]}
    if len(groups)==4 and sum(r["match"] for r in result["rows"])==4:
        result["status"]="MACOS_DYNAMIC_BOTTLE_IDENTITY_PASS"
    (out/"macos-bottle-receipt.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result["status"],flush=True)
    if result["status"]!="MACOS_DYNAMIC_BOTTLE_IDENTITY_PASS":
        raise SystemExit(1)


if __name__=="__main__":
    main()
