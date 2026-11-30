#!/usr/bin/env python3
"""Stage external notice candidates into exact wheels. Never publish or approve."""
import csv
import io
import json
from pathlib import Path
import re
import sys
import zipfile

from seal_native_wheel_notices import (
    require, sha, file_sha, json_bytes, unique_entries, check_record,
    record_hash, write_member,
)

TREE="6a051ee261211ceef1bcbc41d6d29939dccec734"
REVISION="6c701e068bd0432fbe77175115d0b40b45e2b316"
WHEELS={
    "linux-x64":"3c5d2f45a7004465f5c8dade599efcc554cd890f2f8f8906856a058d5f39ed1c",
    "linux-arm64":"81349651ad4304893ac2714b7b29fad44e364266f566160a2a83a456a6fa4ebd",
    "macos-arm64":"5380c061da4fb8e413fa0fe8d1d1a7ec3587f4d0198807a5a8d979beda8a62f7",
    "macos-intel":"f0e9315162f70093c894af13162bfe5e56fb8792241b1bdec63bbbdcea5d98c0",
}
BUNDLE="9a8084975e03028af277fb516188b8e402b090b203100825581149dd9a39ebc7"
SUPPLEMENT="d1fa3fa31107cadecf6b6541b93699dfb95b90540fd34d1ce1109daafa303f32"


def collect(inp):
    payload, provenance={},[]
    specs=[
        ("recipe","consolidation-receipt.json","NOTICE_AND_RECIPE_CANDIDATE_ONLY","notices","notices"),
        ("linux","static-witness.json","STATIC_WITNESS_CANDIDATE_ONLY","source_notices","notices"),
        ("mac","macos-static-witness.json","MACOS_STATIC_WITNESS_CANDIDATE_ONLY","notices","bottle-notices"),
        ("supplement","source-supplement.json","SOURCE_SUPPLEMENT_CANDIDATE_ONLY","notices","notices"),
    ]
    for label,filename,status,key,folder in specs:
        root=inp/label
        receipt=json.loads((root/filename).read_text())
        require(receipt["tree"]==TREE and receipt["status"]==status and not receipt.get("errors"),"receipt mismatch "+label)
        require(receipt.get("distribution_authorized",False) is False,"unexpected authorization")
        for row in receipt[key]:
            digest=row["sha256"]
            require(re.fullmatch(r"[a-f0-9]{64}",digest) is not None,"invalid digest")
            data=(root/folder/digest).read_bytes()
            require(sha(data)==digest,"notice hash mismatch")
            # Installation receipts are provenance, not License-File declarations.
            member=row.get("member",row.get("path",""))
            if Path(member).name=="INSTALL_RECEIPT.json":
                continue
            require(bool(member),"missing notice path")
            rel="third-party/external-candidates/"+digest+".txt"
            payload[rel]=data
            provenance.append({"group":label,"license_file":rel,"source":row})
    require(bool(payload),"empty external candidate payload")
    return payload,provenance


def repack(wheel,platform,payload,provenance,out):
    require(file_sha(wheel)==WHEELS[platform],"wheel identity mismatch")
    with zipfile.ZipFile(wheel) as z:
        entries=unique_entries(z)
        infos={i.filename:i for i in z.infolist() if not i.is_dir()}
    original=dict(entries)
    meta,=[n for n in entries if n.endswith(".dist-info/METADATA")]
    prefix=meta.removesuffix("METADATA")
    record=prefix+"RECORD"
    check_record(entries,record)
    require(not any(n in entries for n in (record+".jws",record+".p7s")),"signed wheel")
    header,body=entries[meta].split(b"\n\n",1)
    require(header.startswith(b"Metadata-Version: 2.4\n"),"unexpected metadata version")
    for rel,data in sorted(payload.items()):
        dest=prefix+"licenses/"+rel
        require(dest not in entries,"notice collision")
        entries[dest]=data
        header+=b"\nLicense-File: "+rel.encode("ascii")
    entries[meta]=header+b"\n\n"+body
    manifest=prefix+"quprs-external-source-review.json"
    require(manifest not in entries,"manifest collision")
    entries[manifest]=json_bytes({"schema":1,"status":"EXTERNAL_NOTICE_REPACK_CANDIDATE_ONLY",
        "tree":TREE,"revision":REVISION,"original_wheel_sha256":WHEELS[platform],
        "review_bundle_sha256":BUNDLE,"supplement_zip_sha256":SUPPLEMENT,
        "notice_files":{n:sha(b) for n,b in sorted(payload.items())},
        "provenance":provenance,"distribution_authorized":False})
    rows=io.StringIO(newline="")
    writer=csv.writer(rows,lineterminator="\n")
    for name,data in sorted(entries.items()):
        if name!=record:
            writer.writerow((name,record_hash(data),len(data)))
    writer.writerow((record,"",""))
    entries[record]=rows.getvalue().encode()
    dest=out/platform/wheel.name
    dest.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for name,data in entries.items():
            if name in infos:
                z.writestr(infos[name],data,compresslevel=1)
            else:
                write_member(z,name,data)
    with zipfile.ZipFile(dest) as z:
        after=unique_entries(z)
        require(z.testzip() is None,"CRC error")
    check_record(after,record)
    require(after==entries,"repack mismatch")
    require(all(after[n]==b for n,b in original.items() if n not in (meta,record)),"original wheel member changed")
    native={n:sha(b) for n,b in original.items() if b[:4]==b"\x7fELF" or b[:4].hex() in
            {"feedface","feedfacf","cefaedfe","cffaedfe","cafebabe","bebafeca","cafebabf","bfbafeca"}}
    require(any("_pathsum_rust" in n for n in native),"missing extension")
    print("EXTERNAL_NOTICE_REPACK_CANDIDATE",platform,"notices",len(payload),"native unchanged",len(native),file_sha(dest),flush=True)
    return {"platform":platform,"wheel":dest.name,"original_sha256":WHEELS[platform],
            "candidate_sha256":file_sha(dest),"native_members":native,"notice_count":len(payload),
            "all_original_nonmetadata_bytes_unchanged":True}


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    payload,provenance=collect(inp)
    receipts=[]
    for platform in WHEELS:
        wheel,=[p for p in (inp/platform).rglob("*.whl") if file_sha(p)==WHEELS[platform]]
        receipts.append(repack(wheel,platform,payload,provenance,out))
    receipt={"status":"EXTERNAL_NOTICE_REPACK_CANDIDATE_ONLY","tree":TREE,"revision":REVISION,
        "review_bundle_sha256":BUNDLE,"supplement_zip_sha256":SUPPLEMENT,"distribution_authorized":False,
        "wheels":receipts,"unique_notice_files":len(payload),"notice_provenance_rows":len(provenance),
        "pending":["applicability review, build-required source and complete relink contract",
                   "actual v0.18.0 versioned artifact admission and owner approval"]}
    (out/"external-notice-repack-receipt.json").write_bytes(json_bytes(receipt))
    print(receipt["status"],"wheels",len(receipts),"unique notices",len(payload),flush=True)


if __name__=="__main__":
    main()
