#!/usr/bin/env python3
"""Bind versioned wheels to prior external evidence only on exact member equality."""
import csv
import io
import json
from pathlib import Path
import sys
import zipfile
from seal_native_wheel_notices import require, sha, file_sha, json_bytes, unique_entries, check_record, record_hash, write_member
from stage_external_notice_wheels import collect as collect_prior_notices, WHEELS as OLD

TREE="751768f295a7f7fae2861eb189cf384c5a1e5551"
REVISION="f7574458cf3f092c9d701171456f8aaef2b2316f"
BUILD_REVISION="d4bec679099b7d38fcf1c8ec07d4237e0e3fba50"
BUILD_BASE="2a510a7bba0d5af612c84fc2822cc29bcea45daa"
NEW={
"linux-x64":"6ace32fee9d8032c71876be1b2fcb0240724121bbfc86498b6662e63801160f1",
"linux-arm64":"2d026976f8e07cd19cbf9736150bce453621cf5ce48d393aa634fa845aeffb51",
"macos-arm64":"9dc37b899115c96eba7fb51cce24961c9422c2af4f66b7669dc0a60300532679",
"macos-intel":"0d696fc724d43a295ce1a0602aed8be9108fc858e602808673c038cb7a039230",
}
SOURCE_ONLY="8625307fc94caeeae43da80f0049867b0831ce17212a3f2d35a2c56c2dc56175"
SOURCE_ONLY_ZIP="a9bb78e8c95542cb421229d50095e27123a57559e37f8c8903213f1d4da123c4"
RUST="545f1ab51e0d8a41466fd71958ca57f3cdd4cee989e3a54024e95ad7d8b0bf71"


def native(entries):
    return {n:sha(b) for n,b in entries.items() if b[:4]==b"\x7fELF" or b[:4].hex() in
            {"feedface","feedfacf","cefaedfe","cffaedfe","cafebabe","bebafeca","cafebabf","bfbafeca"}}


def external(entries):
    return {n:h for n,h in native(entries).items() if "_pathsum_rust" not in n}


def main():
    inp,out=(Path(x).resolve() for x in sys.argv[1:3])
    out.mkdir(parents=True,exist_ok=True)
    r=json.loads((inp/"rust/source-candidate.json").read_text())
    require(r["tree"]==TREE and r["revision"]==BUILD_REVISION and r["rawmocs_version"]=="0.5.1" and r["status"]=="RUST_SOURCE_CANDIDATE_ONLY","versioned rust receipt")
    require(file_sha(inp/"rust"/r["archive"]["name"])==r["archive"]["sha256"]==RUST,"Rust source archive hash")
    sdist,=[p for p in (inp/"sdist").rglob("*.tar.gz")]
    require("0.18.0" in sdist.name and file_sha(sdist)==r["sdist"]["sha256"],"sdist identity")
    prior=json.loads((inp/"source-only/source-only-manifest.json").read_text())
    require(prior["tree"]=="6a051ee261211ceef1bcbc41d6d29939dccec734" and not prior["errors"],"historical source receipt")
    require(file_sha(inp/"source-only/quprs-source-only-candidate.tar.gz")==SOURCE_ONLY,"historical source archive hash")
    payload,provenance=collect_prior_notices(inp)
    result={"status":"VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY","revision":REVISION,"build_revision":BUILD_REVISION,"build_parents":[BUILD_BASE,REVISION],"tree":TREE,
            "rust_source_sha256":RUST,"sdist_sha256":file_sha(sdist),"historical_source_only_sha256":SOURCE_ONLY,
            "historical_source_only_zip_sha256":SOURCE_ONLY_ZIP,"distribution_authorized":False,"wheels":[],"errors":[],
            "pending":["applicable license review and final source-only replacement of prior QuPRS source",
                       "versioned relink and approved immutable publication request"]}
    for platform in NEW:
        old,=[p for p in (inp/("old-"+platform)).rglob("*.whl") if file_sha(p)==OLD[platform]]
        wheel,=[p for p in (inp/platform).rglob("*.whl") if file_sha(p)==NEW[platform]]
        with zipfile.ZipFile(old) as z:
            before=unique_entries(z)
        with zipfile.ZipFile(wheel) as z:
            entries=unique_entries(z)
            infos={i.filename:i for i in z.infolist() if not i.is_dir()}
        original=dict(entries)
        a,b=external(before),external(entries)
        require(len(a)==len(b)==5,"external member inventory")
        unchanged={n:h for n,h in b.items() if a.get(n)==h}
        changed={n:{"old":a.get(n),"new":b.get(n)} for n in sorted(a.keys()|b.keys()) if a.get(n)!=b.get(n)}
        print("VERSIONED_EXTERNAL_IDENTITY",platform,"unchanged",len(unchanged),"changed",len(changed),flush=True)
        for member,delta in changed.items():
            print("EXTERNAL_MEMBER_DRIFT",platform,member,delta,flush=True)
        row={"platform":platform,"old_wheel":OLD[platform],"versioned_wheel":NEW[platform],"external_unchanged":unchanged,"external_changed":changed}
        result["wheels"].append(row)
        if changed:
            result["errors"].append({"platform":platform,"reason":"external native member drift; prior identity cannot be carried forward"})
            continue
        meta,=[n for n in entries if n.endswith(".dist-info/METADATA")]
        prefix=meta.removesuffix("METADATA")
        record=prefix+"RECORD"
        check_record(entries,record)
        require(not any(n in entries for n in (record+".jws",record+".p7s")),"signed wheel")
        header,body=entries[meta].split(b"\n\n",1)
        require(b"\nVersion: 0.18.0\n" in header+b"\n","version metadata")
        native_receipt=json.loads(entries[prefix+"quprs-registry-source.json"])
        require(native_receipt["tree"]==TREE and native_receipt["source_archive_sha256"]==RUST,"registry source binding")
        for rel,data in sorted(payload.items()):
            path=prefix+"licenses/"+rel
            require(path not in entries,"notice collision")
            entries[path]=data
            header+=b"\nLicense-File: "+rel.encode("ascii")
        entries[meta]=header+b"\n\n"+body
        entries[prefix+"quprs-external-source-review.json"]=json_bytes({"tree":TREE,"revision":REVISION,"build_revision":BUILD_REVISION,"build_parents":[BUILD_BASE,REVISION],
            "historical_source_tree":prior["tree"],"historical_source_only_sha256":SOURCE_ONLY,
            "rust_source_sha256":RUST,"original_wheel_sha256":NEW[platform],"external_exact_identity":unchanged,
            "notice_files":{n:sha(b) for n,b in sorted(payload.items())},"provenance":provenance,
            "distribution_authorized":False})
        rows=io.StringIO(newline="")
        writer=csv.writer(rows,lineterminator="\n")
        for name,data in sorted(entries.items()):
            if name!=record:
                writer.writerow((name,record_hash(data),len(data)))
        writer.writerow((record,"",""))
        entries[record]=rows.getvalue().encode()
        dest=out/platform/wheel.name
        dest.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            for name,data in entries.items():
                if name in infos:
                    z.writestr(infos[name],data,compresslevel=1)
                else:
                    write_member(z,name,data)
        with zipfile.ZipFile(dest) as z:
            after=unique_entries(z)
        check_record(after,record)
        require(after==entries and all(after[n]==v for n,v in original.items() if n not in (meta,record)),"repack changed original bytes")
        row.update({"staged_wheel_sha256":file_sha(dest),"native_members":native(original),"notice_count":len(payload)})
        print("VERSIONED_NOTICE_REPACK_PASS",platform,len(payload),file_sha(dest),flush=True)
    if result["errors"]:
        result["status"]="VERSIONED_ARTIFACT_BINDING_INCOMPLETE"
    (out/"versioned-binding.json").write_bytes(json_bytes(result))
    print(result["status"],"platforms",len(result["wheels"]),"errors",len(result["errors"]),flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
