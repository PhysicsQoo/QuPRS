import copy
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from prepare_admitted_release import resolve_crate_pin, resolve_artifact_pin, stage_sdist
from release_delivery import sha, seal_delivery_wheel, check_wheel, verify_record
from release_relink_delta import (PROOF, RECIPE, ROUTE_FILES, REPLACED_SOURCE, FIRST_PARTY_NATIVE,
                                  source_inventory, source_delta, external_members, check_witness,
                                  recipe_delta, check_delta_pin, encode)


class RelinkDeltaTests(unittest.TestCase):
    def setUp(self):
        self.old = {"tree": "old", "sources": {**{n: sha(n.encode()) for n in REPLACED_SOURCE},
                    "external/a": sha(b"a"), "provenance/recipe-receipt.json": sha(b"recipe")}}
        self.raw = encode(self.old)
        self.new = {"tree": "new", "historical_source_tree": "old", "historical_source_only_sha256": sha(b"source"),
                    "sources": {**self.old["sources"], "provenance/v100-source-only-manifest.json": sha(self.raw),
                        "provenance/v101-crate-admission.json": sha(b"crate"),
                        "provenance/v101-relink-witness.json": sha(b"relink")}}

    def test_supported_release_order_and_python_names(self):
        from release_version import version_key, python_from_cargo
        ordered=["0.18.3","0.18.4-alpha.1","0.18.4-beta.1",
                 "0.18.4-rc.2","0.18.4-rc.10","0.18.4","0.19.0-alpha.1"]
        self.assertEqual(sorted(reversed(ordered),key=version_key),ordered)
        self.assertEqual(python_from_cargo("0.18.4-rc.1"),"0.18.4rc1")
        for invalid in ("0.18.4-rc","0.18.4-rc.01","0.18.4rc1","0.18.4+build"):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                version_key(invalid)

    def test_source_delta(self):
        result = source_delta(self.old, self.raw, self.new, "1.0.0", "1.0.1", sha(b"source"))
        self.assertEqual(set(result), {"external/a", "provenance/recipe-receipt.json"})
        for field in ("external/a", "provenance/recipe-receipt.json", "provenance/v100-source-only-manifest.json"):
            n = copy.deepcopy(self.new)
            n["sources"][field] = sha(b"changed")
            with self.subTest(field=field), self.assertRaises(ValueError):
                source_delta(self.old, self.raw, n, "1.0.0", "1.0.1", sha(b"source"))
        for field in ("external/extra", "new/hidden-source"):
            n = copy.deepcopy(self.new)
            n["sources"][field] = sha(b"extra")
            with self.subTest(field=field), self.assertRaises(ValueError):
                source_delta(self.old, self.raw, n, "1.0.0", "1.0.1", sha(b"source"))

    def test_source_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "source.tar.gz"
            m = {"tree": "old", "distribution_authorized": False,
                 "status": "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY", "sources": {"external/a": sha(b"a")}}
            for name, data, valid in [("external/a", b"a", True), ("external/a", b"changed", False),
                                       ("../external/a", b"a", False)]:
                with tarfile.open(p, "w:gz") as t:
                    for n, b in [(name, data), ("source-only-manifest.json", encode(m))]:
                        i = tarfile.TarInfo(n); i.size = len(b); t.addfile(i, io.BytesIO(b))
                if valid:
                    self.assertEqual(source_inventory(p, sha(p.read_bytes()), "old")[0], m)
                else:
                    with self.assertRaises(ValueError):
                        source_inventory(p, sha(p.read_bytes()), "old")

    def test_native_and_witness(self):
        n = {FIRST_PARTY_NATIVE: sha(b"first"), **{"QuPRS/utils/wmc_tools/" + x: sha(x.encode())
              for x in ("ganak", "gpmc")}, **{x: sha(x.encode()) for x in ("lib1", "lib2", "lib3")}}
        ext = external_members(n)
        self.assertEqual(len(ext), 5)
        w = {"tree": "old", "source_sha256": sha(b"source"),
             "status": "EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS", "scope": "representative",
             "distribution_authorized": False, "official_wheel_modified": False,
             "rebuilt_executables_distributed": False, "solver_observations":
                 {x: {"marker": True, "original_count": ["1"], "modified_count": ["1"],
                      "original_sha256": sha(x.encode())} for x in ("ganak", "gpmc")}}
        self.assertEqual(check_witness(encode(w), "old", sha(b"source"), {"linux-x64": ext}), w)
        for key, value in [("marker", False), ("modified_count", ["0"]), ("original_sha256", sha(b"wrong"))]:
            bad = copy.deepcopy(w)
            bad["solver_observations"]["ganak"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_witness(encode(bad), "old", sha(b"source"), {"linux-x64": ext})
        with self.assertRaises(ValueError):
            external_members({**n, "extra": sha(b"extra")})
        with self.assertRaises(ValueError):
            check_witness(encode(w), "new", sha(b"source"), {"linux-x64": ext})

    def test_recipe_delta(self):
        a = {"source_archive": {"sha256": "oldsha"}, "engineering_tree": "oldtree"}
        b = {"source_archive": {"sha256": "newsha"}, "engineering_tree": "newtree"}
        old = {**{n: b"unchanged" for n in ROUTE_FILES}, RECIPE: b'oldsha oldtree len(m["sources"])==134'}
        new = {**old, RECIPE: b'newsha newtree len(m["sources"])==143'}
        self.assertEqual(recipe_delta(old, new, a, b, 134, 143), sha(new[RECIPE]))
        for n in (*ROUTE_FILES, RECIPE):
            changed = {**new, n: new[n] + b"tampered"}
            with self.subTest(n=n), self.assertRaises(ValueError):
                recipe_delta(old, changed, a, b, 134, 143)

    def test_candidate_delta_replay_not_approval(self):
        p={"status":"EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY","distribution_authorized":False,"publication_authorized":False}
        raw=encode(p);a={"distribution_authorized":False,"publication_authorized":False,"delivery":{"external_relink_delta_sha256":sha(raw)}}
        d={"delivery":{"external_relink_delta_sha256":sha(raw)}}
        self.assertEqual(check_delta_pin(a,d,{PROOF:raw},review_only=True),(raw,p))
        with self.assertRaises(ValueError):check_delta_pin(a,d,{PROOF:raw})
        with self.assertRaises(ValueError):check_delta_pin({**a,"publication_authorized":True},d,{PROOF:raw},review_only=True)
        with self.assertRaises(ValueError):check_delta_pin(a,d,{PROOF:raw+b" "},review_only=True)

    def test_assemble_direct_witness_anchor(self):
        from release_relink_delta import assemble_source_candidate, bind_external_wheels, PLATFORMS, WITNESS, ROUTE_FILES, RECIPE, PROOF, file_sha
        from seal_native_wheel_notices import record_hash
        import csv
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            native, crate, relink, dist = (root / n for n in ("native", "crate", "relink", "dist"))
            for directory in (native, crate, relink):
                directory.mkdir()
            packages, anchor_dist = root / "packages", root / "anchor-wheels"
            anchor_dist.mkdir()
            version, tree = "0.18.3", "b" * 40
            old_tree = "a" * 40
            compiler = "1.100.0"
            docs = {"COPYRIGHT.html": b"copyright", "COPYRIGHT-library.html": b"library copyright"}
            retained = {"external/source.tar": b"original external source",
                        **{"toolchain/rust-" + compiler + "/" + n: b for n, b in docs.items()}}
            old_files = {**retained, **{n: b"old" for n in REPLACED_SOURCE}}
            om = {"tree": old_tree, "status": "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY",
                  "sources": {n: sha(b) for n, b in old_files.items()},
                  "distribution_authorized": False, "toolchains": {compiler: "c" * 40}}
            old_source = root / "anchor.tar.gz"
            with tarfile.open(old_source, "w:gz") as tar:
                for n, b in {**old_files, "source-only-manifest.json": encode(om)}.items():
                    i = tarfile.TarInfo(n); i.size = len(b); tar.addfile(i, io.BytesIO(b))
            old_sha = file_sha(old_source)
            rust = native / "native.tar.gz"
            rust.write_bytes(b"current native source")
            rust_sha = file_sha(rust)
            nr = {"status": "RUST_SOURCE_CANDIDATE_ONLY", "tree": tree,
                  "distribution_authorized": False, "publication_authorized": False,
                  "revision": "d" * 40, "sdist": {"name": "quprs-" + version + ".tar.gz", "sha256": sha(b"sdist")},
                  "archive": {"name": rust.name, "sha256": rust_sha}}
            (native / "source-candidate.json").write_bytes(encode(nr))
            sdists = packages / "all-builds-dist-sdist"
            sdists.mkdir(parents=True)
            (sdists / nr["sdist"]["name"]).write_bytes(b"sdist")
            crate_file = crate / ("quprs-" + version + ".crate")
            crate_file.write_bytes(b"current crate")
            (crate / "crate-admission.json").write_bytes(encode({
                "status": "CRATE_ADMISSION_PASS", "tree": tree, "version": version,
                "distribution_authorized": False, "publication_authorized": False, "sha256": file_sha(crate_file)}))
            old_wheels, new_rows, old_request_wheels = {}, [], {}
            external = {"QuPRS/utils/wmc_tools/" + n: b"\x7fELF" + n.encode() for n in ("ganak", "gpmc")}
            external.update({"lib" + str(i): b"\x7fELF" + str(i).encode() for i in range(3)})
            ext = {n: sha(b) for n, b in external.items()}
            runners = {"linux-x64": "ubuntu-latest", "linux-arm64": "ubuntu-24.04-arm",
                       "macos-intel": "macos-15-intel", "macos-arm64": "macos-15"}
            prefix = "quprs.dist-info/"
            def write_wheel(path, members):
                record = prefix + "RECORD"
                buf = io.StringIO(newline="")
                writer = csv.writer(buf, lineterminator="\n")
                for n, b in sorted(members.items()):
                    writer.writerow((n, record_hash(b), len(b)))
                writer.writerow((record, "", ""))
                with zipfile.ZipFile(path, "w") as z:
                    for n, b in members.items():
                        z.writestr(n, b)
                    z.writestr(record, buf.getvalue())
            for platform in sorted(PLATFORMS):
                name = "quprs-" + platform + ".whl"
                old_name = "old-" + platform + ".whl"
                notice_name = "third-party/external-candidates/NOTICE"
                prior_notice = b"original external notice"
                review = {"external_exact_identity": ext, "notice_files": {notice_name: sha(prior_notice)}}
                old_native = {**external, FIRST_PARTY_NATIVE: b"\x7fELFold"}
                write_wheel(anchor_dist / old_name, {**old_native,
                    prefix + "METADATA": b"Metadata-Version: 2.4\nName: quprs\nVersion: 0.18.0\n\n",
                    prefix + "quprs-external-source-review.json": encode(review),
                    prefix + "licenses/" + notice_name: prior_notice})
                old_hash = file_sha(anchor_dist / old_name)
                old_request_wheels[old_name] = {"platform": platform, "sha256": old_hash}
                old_wheels[old_name] = {"filename": old_name, "platform": platform, "sha256": old_hash,
                                        "original_sha256": old_hash, "native_members": {n: sha(b) for n, b in old_native.items()}}
                runner = runners[platform]
                raw_dir = packages / ("all-builds-dist-wheels-" + runner)
                link_dir = packages / ("quprs-wheel-linkage-" + runner)
                raw_dir.mkdir()
                link_dir.mkdir()
                current_native = {**external, FIRST_PARTY_NATIVE: b"\x7fELFnew"}
                write_wheel(raw_dir / name, {**current_native,
                    prefix + "METADATA": ("Metadata-Version: 2.4\nName: quprs\nVersion: " + version + "\nLicense-File: NOTICE.md\n\n").encode(),
                    prefix + "licenses/NOTICE.md": b"Original notice\n",
                    prefix + "quprs-registry-source.json": encode({"tree": tree, "source_archive_sha256": rust_sha}),
                    "QuPRS/utils/wmc_tools/quprs-rustc.txt": ("release: " + compiler + "\ncommit-hash: " + "c" * 40 + "\n").encode()})
                raw_hash = file_sha(raw_dir / name)
                (link_dir / "registry-notice-receipt.json").write_bytes(encode({
                    "status": "REGISTRY_NOTICE_REPACK_PASS", "tree": tree, "wheel": name,
                    "sha256": raw_hash, "source_archive_sha256": rust_sha,
                    "native_members": {n: sha(b) for n, b in current_native.items()}, "distribution_authorized": False}))
                new_rows.append({"platform": platform, "wheel": name, "versioned_wheel": raw_hash})
            bp = dist / "versioned-binding.json"
            rr = {"status": "QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS", "tree": tree, "source_sha256": rust_sha,
                  "distribution_authorized": False, "modified_wheel_distributed": False,
                  "original_wheel_sha256": next(x["versioned_wheel"] for x in new_rows if x["platform"] == "linux-x64")}
            (relink / "relink-witness.json").write_bytes(encode(rr))
            (relink / "original.log").write_bytes(b"QUPRS_RELINK_API_PASS")
            (relink / "modified.log").write_bytes(b"QUPRS_RELINK_API_PASS QUPRS_TEST_ONLY_MPFR_RELINK")
            (relink / "SHA256SUMS").write_text("".join(file_sha(relink / n) + "  " + n + "\n"
                for n in ("relink-witness.json", "original.log", "modified.log")))
            witness = {"tree": old_tree, "source_sha256": old_sha,
                       "status": "EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS", "scope": "representative",
                       "distribution_authorized": False, "official_wheel_modified": False,
                       "rebuilt_executables_distributed": False,
                       "solver_observations": {n: {"marker": True, "original_count": ["1"], "modified_count": ["1"],
                           "original_sha256": ext["QuPRS/utils/wmc_tools/" + n]} for n in ("ganak", "gpmc")}}
            guide = io.BytesIO()
            with zipfile.ZipFile(guide, "w") as z:
                z.writestr(WITNESS, encode(witness))
                for n in ROUTE_FILES:
                    if n != WITNESS:
                        z.writestr(n, b"original route")
                z.writestr(RECIPE, (old_sha+" "+old_tree+' len(m["sources"])=='+str(len(om["sources"]))).encode())
            request = {"engineering_tree": old_tree, "source_archive": {"sha256": old_sha},
                       "sdist": {}, "wheels": old_request_wheels, "dev_revision": "f" * 40}
            delivery = {"status": "FINAL_DELIVERY_CANDIDATE_ONLY", "version": "0.18.0",
                        "engineering_tree": old_tree, "request_sha256": sha(encode(request)),
                        "distribution_authorized": False, "publication_authorized": False, "third_party_rebuilds": 0,
                        "sdist": {}, "wheels": old_wheels, "browser": {"sha256": sha(b"browser"), "source_revision": "f" * 40},
                        "delivery": {"source_url": "source", "source_sha256": old_sha, "guide_url": "guide",
                                     "guide_sha256": sha(guide.getvalue()), "external_relink_witness_sha256": sha(encode(witness))}}
            approval = {"version": "0.18.0", "request": {"sha256": sha(encode(request))},
                        "source_delivery_url": "source", "source_guide_url": "guide",
                        "delivery": {"sha256": sha(encode(delivery)), "guide_sha256": sha(guide.getvalue()),
                                     "browser_sha256": sha(b"browser"), "browser_source_revision": "f" * 40}}
            history = {"tag": "v0.18.0", "commit": "1"*40, "tag_object": "2"*40, "approval_raw": encode(approval), "request_raw": encode(request),
                       "delivery_raw": encode(delivery), "source": old_source, "guide": guide.getvalue()}
            binding = bind_external_wheels(history, version, tree, "e" * 40, packages, native, anchor_dist, dist)
            self.assertEqual(len(binding["wheels"]), 4)
            self.assertEqual({x["rust_toolchain"] for x in binding["wheels"]}, {compiler})
            self.assertEqual({x["notice_count"] for x in binding["wheels"]}, {3})
            self.assertFalse(binding["publication_authorized"])
            self.assertEqual(json.loads(bp.read_bytes()), binding)
            args = (history, version, tree, bp, dist, native, crate, relink)
            one, two = root / "one", root / "two"
            manifest = assemble_source_candidate(*args, one)
            self.assertEqual(manifest, assemble_source_candidate(*args, two))
            filename = "quprs-v" + version + "-source-only-candidate.tar.gz"
            self.assertEqual(file_sha(one / filename), file_sha(two / filename))
            self.assertEqual(manifest["external_exact_identity"], 20)
            self.assertFalse(manifest["distribution_authorized"])
            self.assertFalse(manifest["publication_authorized"])
            self.assertEqual({n: manifest["sources"][n] for n in retained}, {n: sha(b) for n, b in retained.items()})
            changed = copy.deepcopy(binding)
            changed["wheels"][0]["staged_wheel_sha256"] = sha(b"changed")
            bp.write_bytes(encode(changed))
            rejected = root / "rejected"
            with self.assertRaisesRegex(ValueError, "current admitted wheel digest"):
                assemble_source_candidate(*args, rejected)
            self.assertFalse(rejected.exists())
            bp.write_bytes(encode(binding))
            witness_path = relink / "modified.log"
            witness_bytes = witness_path.read_bytes()
            witness_path.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "native relink artifact digest"):
                assemble_source_candidate(*args, rejected)
            self.assertFalse(rejected.exists())
            witness_path.write_bytes(witness_bytes)
            wheel = dist / binding["wheels"][0]["wheel"]
            with zipfile.ZipFile(wheel) as z:
                payload = {n: z.read(n) for n in z.namelist()}
            payload["lib0"] += b"changed external binary"
            with zipfile.ZipFile(wheel, "w") as z:
                for n, b in payload.items():
                    z.writestr(n, b)
            changed["wheels"][0]["staged_wheel_sha256"] = file_sha(wheel)
            bp.write_bytes(encode(changed))
            with self.assertRaisesRegex(ValueError, "external native member drift"):
                assemble_source_candidate(*args, rejected)
            self.assertFalse(rejected.exists())

    def test_explicit_delta_approval(self):
        p = {"status": "EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY", "distribution_authorized": False,
             "publication_authorized": False}
        raw = encode(p)
        a = {"distribution_authorized": True, "publication_authorized": True, "relink_review": "PASS",
             "delivery": {"external_relink_delta_sha256": sha(raw)}}
        d = {"delivery": {"external_relink_delta_sha256": sha(raw)}}
        self.assertEqual(check_delta_pin(a, d, {PROOF: raw}), (raw, p))
        for k in ("distribution_authorized", "publication_authorized", "relink_review"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                check_delta_pin({**a, k: False}, d, {PROOF: raw})
        with self.assertRaises(ValueError):
            check_delta_pin(a, d, {PROOF: raw + b" "})
        with self.assertRaises(ValueError):
            check_delta_pin(a, {"delivery": {"external_relink_delta_sha256": sha(b"wrong")}}, {PROOF: raw})



class CrateProducerTests(unittest.TestCase):
    def test_exact_release_ready_crate_location(self):
        revision="a"*40
        request={"producer_run":42,"revision":revision}
        approval={"crate":{"sha256":"b"*64,"rust_toolchain":"1.100.0"}}
        branch={"ref":"dev","sha":revision,"repo":{"id":7}}
        producer={"id":42,"path":".github/workflows/release-ready-main.yml",
                  "event":"pull_request","head_branch":"dev","head_sha":revision,
                  "repository":{"id":7},"pull_requests":[{"head":branch,
                  "base":{"ref":"main","repo":{"id":7}}}]}
        jobs={"total_count":1,"jobs":[{"name":"Release-Ready / Required",
              "status":"completed","conclusion":"success","run_id":42}]}
        artifacts={"total_count":1,"artifacts":[{"name":"quprs-native-crate-candidate",
                   "expired":False,"id":17,"digest":"sha256:"+"c"*64}]}
        with patch("prepare_admitted_release.api",side_effect=[jobs,artifacts]):
            self.assertEqual(resolve_crate_pin(approval,request,producer),
                             {**approval["crate"],"artifact_id":17,"run_id":42,"zip_sha256":"c"*64})
        from prepare_admitted_release import require_release_ready
        request2={**request,"browser_producer_run":43,"source_relink_run":42,"final_smoke_run":42}
        delivery_job={**jobs["jobs"][0],"name":"Release-Ready / Delivery candidate"}
        with patch("prepare_admitted_release.api",return_value={"total_count":2,"jobs":[*jobs["jobs"],delivery_job]}):
            self.assertEqual(require_release_ready(request2,producer),42)
        with patch("prepare_admitted_release.api",return_value=jobs), self.assertRaisesRegex(ValueError,"release delivery producer required check"):
            require_release_ready(request2,producer)
        for bad in ({**producer,"path":".github/workflows/python-publish.yml"},
                    {**producer,"head_sha":"d"*40},{**producer,"pull_requests":[]}):
            with self.assertRaises(ValueError):
                resolve_crate_pin(approval,request,bad)
        for j,a in (({"total_count":2,"jobs":jobs["jobs"]},artifacts),
                    ({"total_count":1,"jobs":[{**jobs["jobs"][0],"conclusion":"failure"}]},artifacts),
                    (jobs,{"total_count":0,"artifacts":[]}),
                    (jobs,{"total_count":2,"artifacts":artifacts["artifacts"]*2}),
                    (jobs,{"total_count":1,"artifacts":[{**artifacts["artifacts"][0],"expired":True}]}),
                    (jobs,{"total_count":1,"artifacts":[{**artifacts["artifacts"][0],"digest":"invalid"}]})):
            with patch("prepare_admitted_release.api",side_effect=[j,a]), self.assertRaises(ValueError):
                resolve_crate_pin(approval,request,producer)
        with self.assertRaises(ValueError):
            resolve_crate_pin({"crate":{**approval["crate"],"artifact_id":17}},request,producer)
        legacy={**approval["crate"],"artifact_id":17,"run_id":43,"zip_sha256":"c"*64}
        with patch("prepare_admitted_release.successful_run") as verified:
            self.assertEqual(resolve_crate_pin({"crate":legacy},request,producer),legacy)
            verified.assert_called_once_with(43)


class SdistProducerTests(unittest.TestCase):
    def test_unique_sdist_location_and_exact_bytes(self):
        name="all-builds-dist-sdist"
        item={"name":name,"expired":False,"id":18,"digest":"sha256:"+"d"*64}
        result={"total_count":1,"artifacts":[item]}
        with patch("prepare_admitted_release.api",return_value=result) as api:
            pin=resolve_artifact_pin(42,name)
            self.assertEqual(pin,{"artifact_id":18,"run_id":42,"zip_sha256":"d"*64})
            api.assert_called_once_with("actions/runs/42/artifacts?name=all-builds-dist-sdist&per_page=100")
        for bad in ({**item,"name":"quprs-native-crate-candidate"},{**item,"expired":True}):
            with patch("prepare_admitted_release.api",return_value={"total_count":1,"artifacts":[bad]}),self.assertRaises(ValueError):
                resolve_artifact_pin(42,name)
        filename="quprs-1.0.0.tar.gz"
        payload=b"reviewed sdist"
        a={"version":"1.0.0"}
        r={"sdist":{"name":filename,"sha256":sha(payload)}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for entries,valid in (([(filename,payload)],True),
                                  ([(filename,b"changed")],False),
                                  ([(filename,payload),("extra",b"x")],False)):
                raw=io.BytesIO()
                with zipfile.ZipFile(raw,"w") as z:
                    for key,value in entries:
                        z.writestr(key,value)
                with patch("prepare_admitted_release.archive",return_value=zipfile.ZipFile(raw)):
                    if valid:
                        stage_sdist(a,r,pin,root,root)
                        self.assertEqual((root/filename).read_bytes(),payload)
                    else:
                        with self.assertRaises(ValueError):
                            stage_sdist(a,r,pin,root,root)


class WheelDeliveryTests(unittest.TestCase):
    def test_notice_only_seal(self):
        import base64
        import csv
        import hashlib

        prefix="quprs-1.0.0.dist-info/"
        record=prefix+"RECORD"
        native="QuPRS/_pathsum_rust.abi3.so"
        entries={prefix+"METADATA":b"Name: quprs\nVersion: 1.0.0\nLicense-File: NOTICE.md\n\nDescription\n",
                 prefix+"licenses/NOTICE.md":b"Original notice\n",
                 native:b"\x7fELFnative bytes"}
        rows=io.StringIO(newline="")
        writer=csv.writer(rows,lineterminator="\n")
        for name,data in sorted(entries.items()):
            writer.writerow([name,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("="),len(data)])
        writer.writerow([record,"",""])
        entries[record]=rows.getvalue().encode()
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as z:
            for name,data in entries.items():
                info=zipfile.ZipInfo(name)
                info.create_system=3
                info.external_attr=(0o100755 if name==native else 0o100644)<<16
                z.writestr(info,data)
        original=raw.getvalue()
        name="quprs-1.0.0-cp311-abi3-manylinux_x86_64.whl"
        row={"sha256":sha(original),"platform":"linux-x64"}
        delivery={"source_url":"https://example.invalid/source","guide_url":"https://example.invalid/guide",
                  "source_sha256":"a"*64}
        notice=("\n## Corresponding source and relinking\n"+"\n".join(delivery.values())).encode()
        modified,result=seal_delivery_wheel(original,name,row,delivery,notice)
        self.assertEqual(result["native_members"],{native:sha(entries[native])})
        self.assertEqual(set(result["changed_files"]),{record,prefix+"METADATA",prefix+"licenses/NOTICE.md"})
        self.assertEqual(seal_delivery_wheel(original,name,row,delivery,notice),(modified,result))
        check_wheel(original,modified,result,delivery)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,{**row,"sha256":"0"*64},delivery,notice)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,row,{**delivery,"source_url":"http://example.invalid/source"},notice)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,row,delivery,b"missing pointers")
        with self.assertRaises(ValueError):
            seal_delivery_wheel(modified,name,{**row,"sha256":sha(modified)},delivery,notice)




    def test_browser_producer_selection(self):
        from prepare_release_candidate import browser_pins, BROWSER_PREFIX
        revision="a"*40
        run={"id":42,"path":".github/workflows/website-deploy.yml","event":"push","head_branch":"dev",
             "head_sha":revision,"repository":{"full_name":"PhysicsQoo/QuPRS"},
             "head_repository":{"full_name":"PhysicsQoo/QuPRS"}}
        jobs={"total_count":2,"jobs":[{"name":BROWSER_PREFIX+n,"status":"completed","conclusion":"success","id":i}
                                     for i,n in enumerate(("core","validate"),1)]}
        pin={"artifact_id":17,"run_id":42,"zip_sha256":"b"*64}
        with patch("prepare_release_candidate.api",return_value=jobs), \
             patch("prepare_release_candidate.resolve_artifact_pin",return_value=pin):
            self.assertEqual(browser_pins(run,revision),{"quprs-core":pin,"tested-browser-site":pin})
            with self.assertRaisesRegex(ValueError,"Browser producer source"):
                browser_pins(run,"c"*40)
        failed=copy.deepcopy(jobs);failed["jobs"][1]["conclusion"]="failure"
        with patch("prepare_release_candidate.api",return_value=failed):
            self.assertIsNone(browser_pins(run,revision))
        with patch("prepare_release_candidate.api",return_value=jobs), \
             patch("prepare_release_candidate.resolve_artifact_pin",return_value=None):
            self.assertIsNone(browser_pins(run,revision))
        with patch("prepare_admitted_release.api",return_value={"total_count":0,"artifacts":[]}):
            self.assertIsNone(resolve_artifact_pin(42,"quprs-core",allow_missing=True))
            with self.assertRaises(ValueError):
                resolve_artifact_pin(42,"quprs-core")
        with patch("prepare_admitted_release.api",return_value={"total_count":2,"artifacts":[{},{}]}):
            with self.assertRaises(ValueError):
                resolve_artifact_pin(42,"quprs-core",allow_missing=True)

    def test_browser_build_inputs(self):
        from release_delivery import browser_build_inputs
        revision="a"*40
        lock=b"actual Cargo.lock"
        wasm=b"tested core"
        site={"pkg/quprs_web_bg.wasm":wasm,"source-sha.txt":revision.encode(),
              "build-provenance.json":encode({"source_sha":revision})}
        raw=("release: 1.100.1\ncommit-hash: "+"b"*40+"\n").encode()
        files={"web/pkg/quprs_web_bg.wasm":wasm,"build-evidence/Cargo.lock":lock,
               "build-evidence/rustc-vV.txt":raw,"build-evidence/COPYRIGHT.html":b"copyright",
               "build-evidence/COPYRIGHT-library.html":b"library copyright"}
        with tempfile.TemporaryDirectory() as tmp:
            core=Path(tmp)/"core.zip"
            def write(members):
                with zipfile.ZipFile(core,"w") as z:
                    for n,b in members.items():z.writestr(n,b)
            write(files)
            self.assertEqual(browser_build_inputs(core,site,lock,revision)[:3],(raw,"1.100.1","b"*40))
            for name,bad in (("web/pkg/quprs_web_bg.wasm",b"changed"),("build-evidence/Cargo.lock",b"other"),
                             ("build-evidence/rustc-vV.txt",raw+b"release: 1.100.0\n"),
                             ("build-evidence/COPYRIGHT.html",b"")):
                write({**files,name:bad})
                with self.assertRaises(ValueError):
                    browser_build_inputs(core,site,lock,revision)

    def test_browser_rawmocs_versioned_pin_and_source(self):
        from release_delivery import verify_rawmocs_browser
        v="0.5.4"; rev="a"*40; prefix=f"engines/rawmocs-v{v}/"
        payload={"rawmocs.js":b"js","rawmocs.wasm":b"\x00asm-data","worker.js":b"worker",
                 "THIRD-PARTY-NOTICES.txt":b"notice","REBUILD.md":b"rebuild","licenses/rawmocs/LICENSE":b"MIT"}
        def zip_bytes(files):
            out=io.BytesIO()
            with zipfile.ZipFile(out,"w") as z:
                for n,b in files.items():z.writestr(n,b)
            return out.getvalue()
        dist=f"rawmocs-{v}-wasm.zip"; source=f"rawmocs-{v}-wasm-source.zip"
        candidate="sha256:"+"b"*64
        review=encode({"status":"APPROVED_FOR_REDISTRIBUTION","scope":"binary-corresponding-source-licenses",
                       "revision":rev,"version":v,"candidate_digest":candidate})
        blobs={dist:zip_bytes(payload),source:zip_bytes({"source.rs":b"source"}),"wasm-review.json":review}
        crate=sha(b"crate")
        prov={"solver":"RaWMoCS","status":"released","revision":rev,"version":v,"candidate_digest":candidate,
              "crate_sha256":crate,"distribution_zip_sha256":sha(blobs[dist]),"source_zip_sha256":sha(blobs[source]),
              "review_sha256":sha(review),"distribution_sha256":{n:sha(payload[n]) for n in ("rawmocs.js","rawmocs.wasm","worker.js")},
              "license_sha256":{n:sha(b) for n,b in payload.items() if n not in ("rawmocs.js","rawmocs.wasm","worker.js")}}
        blobs["wasm-provenance.json"]=encode(prov)
        blobs["wasm-SHA256SUMS"]=b"".join((sha(b)+"  "+n+"\n").encode() for n,b in sorted(blobs.items()))
        pin={"version":v,"revision":rev,"release_id":42,"assets":{**{n:{"sha256":sha(b)} for n,b in blobs.items()},f"rawmocs-{v}.crate":{"sha256":crate}}}
        files={prefix+n:b for n,b in {**payload,**blobs}.items()}
        companion={"version":v,"revision":rev,"release_id":42,"distribution_zip_sha256":sha(blobs[dist]),
                   "provenance_sha256":sha(blobs["wasm-provenance.json"]),
                   "files":{n.removeprefix("engines/"):sha(b) for n,b in files.items()}}
        files["engines/RAWMOCS_PROVENANCE.json"]=encode(companion)
        self.assertEqual(verify_rawmocs_browser(files,pin)["wasm_sha256"],sha(payload["rawmocs.wasm"]))
        for n in (prefix+source,prefix+"rawmocs.wasm",prefix+"licenses/rawmocs/LICENSE",prefix+"wasm-review.json"):
            with self.subTest(n=n),self.assertRaises(ValueError):
                verify_rawmocs_browser({**files,n:b"tampered"},pin)
        with self.assertRaises(ValueError):
            verify_rawmocs_browser({**files,"engines/rawmocs-v0.5.1/rawmocs.wasm":b"old"},pin)

    def test_browser_supplement_uses_current_lock_and_reuses_only_matching_crates(self):
        from release_delivery import refresh_browser_supplement
        with tempfile.TemporaryDirectory() as tmp:
            native=Path(tmp)/"native.tar.gz"
            with tarfile.open(native,"w:gz") as z:
                data=b"{}"; info=tarfile.TarInfo("native-source/vendor/covered-1/.cargo-checksum.json");info.size=len(data);z.addfile(info,io.BytesIO(data))
            old=io.BytesIO()
            with zipfile.ZipFile(old,"w") as z:
                z.writestr("reuse-1.crate",b"same");z.writestr("obsolete-1.crate",b"old")
            registry={("covered","1"):sha(b"covered"),("reuse","1"):sha(b"same"),("fresh","2"):sha(b"new")}
            def fetch(n,v):
                self.assertEqual((n,v),("fresh","2"));return b"new"
            result=refresh_browser_supplement(native,registry,old.getvalue(),fetch)
            with zipfile.ZipFile(io.BytesIO(result)) as z:
                self.assertEqual({n:z.read(n) for n in z.namelist()},{"reuse-1.crate":b"same","fresh-2.crate":b"new"})
            with self.assertRaisesRegex(ValueError,"crate digest"):
                refresh_browser_supplement(native,registry,old.getvalue(),lambda *_:b"wrong")

    def test_browser_gpmc_notice_update_is_source_bound(self):
        from release_delivery import verify_gpmc_source_delta
        def archive(notice,code=b"same"):
            out=io.BytesIO()
            with tarfile.open(fileobj=out,mode="w:gz") as z:
                for n,b in {"source-bundle/QuPRS-browser-NOTICE.md":notice,"source-bundle/gpmc.cpp":code}.items():
                    m=tarfile.TarInfo(n);m.size=len(b);z.addfile(m,io.BytesIO(b))
            return out.getvalue()
        verify_gpmc_source_delta(archive(b"new"),archive(b"old"),b"new",b"old")
        with self.assertRaisesRegex(ValueError,"source drift"):
            verify_gpmc_source_delta(archive(b"new",b"tampered"),archive(b"old"),b"new",b"old")
        with self.assertRaisesRegex(ValueError,"notice"):
            verify_gpmc_source_delta(archive(b"forged"),archive(b"old"),b"new",b"old")

    def test_browser_current_target_notices_follow_versions_and_declared_license(self):
        from release_delivery import current_browser_notices
        with tempfile.TemporaryDirectory() as tmp:
            vendor=Path(tmp); p=vendor/"new-crate-2.0.0";p.mkdir()
            (p/"Cargo.toml").write_text('[package]\nname="new-crate"\nversion="2.0.0"\nlicense-file="terms.txt"\n')
            (p/"terms.txt").write_bytes(b"new license")
            (p/"NOTICE").write_bytes(b"new notice")
            registry={("new-crate","2.0.0"):sha(b"crate"),("not-in-target","1"):sha(b"other")}
            normal={("new-crate","2.0.0"),("quprs-web","0.18.8")}
            rows,payload=current_browser_notices(vendor,registry,normal,{"COPYRIGHT.html":b"toolchain"})
            self.assertEqual(rows[0]["registry_checksum"],registry["new-crate","2.0.0"])
            self.assertEqual(rows[0]["notice_candidates"],{"terms.txt":sha(b"new license"),"NOTICE":sha(b"new notice")})
            self.assertEqual(payload["licenses/quprs-core/registry/new-crate-2.0.0/terms.txt"],b"new license")
            self.assertEqual(payload["licenses/quprs-core/toolchain/COPYRIGHT.html"],b"toolchain")
            self.assertEqual(len(rows),1)
            (p/"terms.txt").write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"missing notice"):
                current_browser_notices(vendor,registry,normal,{})

    def test_final_delivery_assembly_and_replay(self):
        from release_delivery import assemble_delivery, check_site, stage_delivery
        from release_relink_delta import PLATFORMS, WITNESS, file_sha
        from seal_native_wheel_notices import record_hash
        import csv
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            version, tree, rev="1.0.1","b"*40,"c"*40
            old_tree="a"*40
            dist=root/"bound";dist.mkdir()
            offline=root/"offline";offline.mkdir()
            ext={"QuPRS/utils/wmc_tools/"+n:b"\x7fELF"+n.encode() for n in ("ganak","gpmc")}
            ext.update({"lib"+str(i):b"\x7fELF"+str(i).encode() for i in range(3)})
            native={**ext,FIRST_PARTY_NATIVE:b"\x7fELFnew"}
            old_wheels={};old_rows={};wheels={}
            prefix="quprs.dist-info/"
            for platform in sorted(PLATFORMS):
                name="quprs-"+platform+".whl"
                data={**native,prefix+"METADATA":b"Name: quprs\nVersion: 1.0.1\nLicense-File: NOTICE.md\n\nDescription\n",
                      prefix+"licenses/NOTICE.md":b"Original notice\n"}
                record=prefix+"RECORD"
                buf=io.StringIO(newline="")
                writer=csv.writer(buf,lineterminator="\n")
                for n,b in sorted(data.items()):
                    writer.writerow((n,record_hash(b),len(b)))
                writer.writerow((record,"",""))
                with zipfile.ZipFile(dist/name,"w") as z:
                    for n,b in data.items():z.writestr(n,b)
                    z.writestr(record,buf.getvalue())
                wheels[name]={"platform":platform,"sha256":file_sha(dist/name)}
                old_name="old-"+platform+".whl"
                h=sha(old_name.encode())
                old_rows[old_name]={"platform":platform,"sha256":h}
                old_wheels[old_name]={"filename":old_name,"platform":platform,"sha256":h,"original_sha256":h,
                    "native_members":{n:sha(b) for n,b in {**ext,FIRST_PARTY_NATIVE:b"\x7fELFold"}.items()}}
            old_files={**{n:b"old" for n in REPLACED_SOURCE},"external/source.tar":b"retained source"}
            def write_source(path, files, metadata):
                m={**metadata,"status":"VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY","distribution_authorized":False,
                   "sources":{n:sha(b) for n,b in files.items()}}
                with tarfile.open(path,"w:gz") as z:
                    for n,b in {**files,"source-only-manifest.json":encode(m)}.items():
                        i=tarfile.TarInfo(n);i.size=len(b);z.addfile(i,io.BytesIO(b))
                return m
            old_source=root/"old.tar.gz"
            om=write_source(old_source,old_files,{"tree":old_tree})
            old_sha=file_sha(old_source)
            rust_sha=sha(b"native source")
            rr=encode({"status":"QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS","tree":tree,"source_sha256":rust_sha,
                       "distribution_authorized":False,"modified_wheel_distributed":False})
            relink=root/"relink-witness.json";relink.write_bytes(rr)
            current_files={**old_files,**{n:b"current" for n in REPLACED_SOURCE},
                           "provenance/v100-source-only-manifest.json":encode(om),
                           "provenance/v101-crate-admission.json":b"crate",
                           "provenance/v101-relink-witness.json":rr}
            source=root/("quprs-v"+version+"-source-only-candidate.tar.gz")
            nm=write_source(source,current_files,{"tree":tree,"revision":rev,"rust_source_sha256":rust_sha,
                "historical_source_tree":old_tree,"historical_source_only_sha256":old_sha,
                "external_exact_identity":20,"staged_wheels":{v["platform"]:v["sha256"] for v in wheels.values()}})
            srcsha=file_sha(source)
            witness=encode({"tree":old_tree,"source_sha256":old_sha,"status":"EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS",
                "scope":"representative","distribution_authorized":False,"official_wheel_modified":False,
                "rebuilt_executables_distributed":False,"solver_observations":{n:{"marker":True,"original_count":["1"],
                    "modified_count":["1"],"original_sha256":sha(ext["QuPRS/utils/wmc_tools/"+n])} for n in ("ganak","gpmc")}})
            def recipe(digest, t, m):
                return (digest+" "+t+' len(m["sources"])=='+str(len(m["sources"]))).encode()
            guide=io.BytesIO()
            with zipfile.ZipFile(guide,"w") as z:
                for n in ROUTE_FILES:z.writestr(n,witness if n==WITNESS else b"route")
                z.writestr(RECIPE,recipe(old_sha,old_tree,om))
            old_request={"engineering_tree":old_tree,"source_archive":{"sha256":old_sha},
                         "sdist":{},"wheels":old_rows,"dev_revision":"f"*40}
            old_delivery={"status":"FINAL_DELIVERY_CANDIDATE_ONLY","version":"1.0.0","engineering_tree":old_tree,
                "request_sha256":sha(encode(old_request)),"distribution_authorized":False,"publication_authorized":False,
                "third_party_rebuilds":0,"sdist":{},"wheels":old_wheels,
                "browser":{"sha256":sha(b"browser"),"source_revision":"f"*40},
                "delivery":{"source_url":"source","source_sha256":old_sha,"guide_url":"guide",
                            "guide_sha256":sha(guide.getvalue()),"external_relink_witness_sha256":sha(witness)}}
            old_approval={"version":"1.0.0","request":{"sha256":sha(encode(old_request))},
                "source_delivery_url":"source","source_guide_url":"guide","delivery":{"sha256":sha(encode(old_delivery)),
                "guide_sha256":sha(guide.getvalue()),"browser_sha256":sha(b"browser"),"browser_source_revision":"f"*40}}
            history={"tag":"v1.0.0","commit":"1"*40,"tag_object":"2"*40,"approval_raw":encode(old_approval),
                "request_raw":encode(old_request),"delivery_raw":encode(old_delivery),"source":old_source,"guide":guide.getvalue()}
            (offline/RECIPE).write_bytes(recipe(srcsha,tree,nm))
            (offline/"prepare_browser_core_vendor.py").write_bytes(b"recipe")
            wasm={"pkg/quprs_web_bg.wasm":b"core","engines/gpmc.wasm":b"gpmc",
                  "engines/phase.wasm":b"phase","engines/rawmocs/rawmocs.wasm":b"rawmocs"}
            hashes={n:sha(b) for n,b in wasm.items()}
            site={**wasm,"source-sha.txt":rev.encode(),"NOTICE.md":b"Original notice",
                  "build-provenance.json":encode({"source_sha":rev,"core_wasm_sha256":hashes["pkg/quprs_web_bg.wasm"],
                    "gpmc_wasm_sha256":hashes["engines/gpmc.wasm"],"phase_wasm_sha256":hashes["engines/phase.wasm"],
                    "rawmocs_wasm_sha256":hashes["engines/rawmocs/rawmocs.wasm"]})}
            offraw=encode({"status":"V101_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS","engineering_tree":tree,
                "source_revision":rev,"source_archive_sha256":srcsha,"native_source_sha256":rust_sha,
                "distribution_authorized":False,"publication_authorized":False,"core_wasm_sha256":hashes["pkg/quprs_web_bg.wasm"],
                "workspace_sha256":sha(b"workspace"),"notice_payload":{"licenses/quprs-core/NOTICE":sha(b"license")}})
            (offline/"offline-source-browser-replay.json").write_bytes(offraw)
            url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v"+version+"/"
            pointers=(url+source.name+"\n"+url+"quprs-v"+version+"-source-delivery.zip").encode()
            prepared={**site,"NOTICE.md":site["NOTICE.md"]+pointers,"SOURCE_DELIVERY.md":pointers,
                "engines/sources/quprs-core/REBUILD.md":pointers,"THIRD_PARTY_NOTICES.md":pointers,
                "licenses/quprs-core/NOTICE":b"license","core-target-notice-review.json":offraw,
                "engines/sources/quprs-core/quprs-core-workspace.tar.gz":b"workspace",
                "engines/sources/quprs-core/prepare_browser_core_vendor.py":b"recipe"}
            tested_zip,prepared_zip=root/"tested.zip",root/"prepared.zip"
            def write_site(path,members):
                with zipfile.ZipFile(path,"w") as z:
                    for n,b in members.items():z.writestr(n,b)
            write_site(tested_zip,site);write_site(prepared_zip,prepared)
            from prepare_release_candidate import make_request
            stage={"version":version,"tree":tree,"revision":rev,"run":42,"browser_run":43,
                   "browser_inputs":{},"producer_revision":rev,
                   "sdist":{"name":"quprs-"+version+".tar.gz","sha256":sha(b"sdist")}}
            binding={"tree":tree,"revision":rev,"status":"VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY",
                     "errors":[],"distribution_authorized":False,"publication_authorized":False,
                     "sdist_sha256":stage["sdist"]["sha256"],
                     "wheels":[{"wheel":name,"platform":row["platform"],"staged_wheel_sha256":row["sha256"],
                                "versioned_wheel":row["sha256"]} for name,row in wheels.items()]}
            pins={k:{"artifact_id":i,"run_id":42,"zip_sha256":sha(k.encode())}
                  for i,k in enumerate(("binding","source","relink"),1)}
            request=make_request(stage,binding,source,offraw,tested_zip,prepared_zip,pins)
            self.assertEqual(set(request["inputs"]),{"binding","source","relink"})
            self.assertEqual(request["producer_run"],42)
            self.assertFalse(request["publication_authorized"])
            with self.assertRaisesRegex(ValueError,"same-run candidate artifacts"):
                make_request(stage,binding,source,offraw,tested_zip,prepared_zip,
                             {**pins,"source":{**pins["source"],"run_id":43}})
            raw=encode(request)
            args=(history,raw,dist,source,relink,offline,tested_zip,prepared_zip)
            final=root/"final";again=root/"again"
            result=assemble_delivery(*args,final)
            self.assertEqual(result,assemble_delivery(*args,again))
            self.assertEqual((final/"SHA256SUMS").read_bytes(),(again/"SHA256SUMS").read_bytes())
            self.assertFalse(result["publication_authorized"])
            self.assertEqual(result["browser"]["wasm"],hashes)
            self.assertIn(PROOF,check_site((final/result["browser"]["name"]).read_bytes(),result))
            # Replay the exact emitted ZIP through the existing publisher consumer.
            # Only the network retrieval of signed history is replaced by the fixture.
            from shutil import copyfile, copytree
            out=root/"replay";(out/"source").mkdir(parents=True)
            copyfile(source,out/"source"/source.name);copytree(dist,out/"python")
            d=result["delivery"]
            approval={"version":version,"request":{"sha256":sha(raw)},"source_delivery_url":d["source_url"],
                "source_guide_url":d["guide_url"],"distribution_authorized":True,"publication_authorized":True,
                "relink_review":"PASS","delivery":{"sha256":file_sha(final/"final-delivery-candidate.json"),
                "guide_sha256":d["guide_sha256"],"browser_sha256":result["browser"]["sha256"],
                "browser_source_revision":rev,"external_relink_delta_sha256":d["external_relink_delta_sha256"]}}
            with zipfile.ZipFile(root/"delivery.zip","w") as z:
                for p in sorted(final.rglob("*")):
                    if p.is_file():z.write(p,p.relative_to(final).as_posix())
            with patch("release_relink_delta.load_history",return_value=history):
                with zipfile.ZipFile(root/"delivery.zip") as z:self.assertEqual(stage_delivery(approval,request,z,out),result)
            for n,row in result["wheels"].items():
                self.assertEqual(file_sha(out/"python"/n),row["sha256"])
            prepared["engines/gpmc.wasm"]+=b"changed"
            write_site(prepared_zip,prepared)
            request["prepared_browser_zip_sha256"]=file_sha(prepared_zip)
            with self.assertRaisesRegex(ValueError,"tested Browser payload changed"):
                assemble_delivery(history,encode(request),*args[2:],root/"rejected")
            self.assertFalse((root/"rejected").exists())



class AutoCandidateProducerTests(unittest.TestCase):
    def test_discovery_requires_exact_promotion_and_same_attempt(self):
        from prepare_admitted_release import discover_candidate
        head="a"*40;revision="b"*40;tree="c"*40
        branch={"ref":"dev","sha":revision,"repo":{"id":7,"full_name":"PhysicsQoo/QuPRS"}}
        target={"ref":"main","repo":{"id":7,"full_name":"PhysicsQoo/QuPRS"}}
        pr={"number":21,"merged_at":"2026-12-03","merge_commit_sha":head,"head":branch,"base":target}
        producer={"id":42,"path":".github/workflows/release-ready-main.yml","event":"pull_request",
                  "head_branch":"dev","head_sha":revision,"repository":{"id":7},
                  "pull_requests":[pr],"run_attempt":2}
        found={"total_count":1,"workflow_runs":[producer]}
        # The latest workflow attempt may reuse an earlier successful delivery.
        producer["run_attempt"]=3
        jobs={"total_count":2,"jobs":[{"name":name,"status":"completed","conclusion":"success","run_id":42,"run_attempt":3,
              "started_at":"2026-12-03T22:41:51Z","completed_at":"2026-12-03T22:49:27Z","runner_name":"runner-1"}
              for name in ("Release-Ready / Required","Release-Ready / Delivery candidate")]}
        earlier={"total_count":2,"jobs":[{**j,"run_attempt":2} for j in jobs["jobs"]]}
        initial={"total_count":2,"jobs":[{**j,"run_attempt":1,"conclusion":"failure"} for j in jobs["jobs"]]}
        expected=["quprs-release-"+name+"-2" for name in ("request","delivery","binding","source","relink")]
        expected+=["quprs-native-crate-candidate","all-builds-dist-sdist"]
        with patch("prepare_admitted_release.api",side_effect=[[pr],found,jobs,earlier,initial]), \
             patch("prepare_admitted_release.run",return_value=tree.encode()), \
             patch("prepare_admitted_release.successful_run",return_value=producer), \
             patch("prepare_admitted_release.resolve_artifact_pin",return_value={"run_id":42}) as pin:
            result=discover_candidate("0.18.3",head)
            self.assertEqual(result["revision"],revision)
            self.assertEqual(result["exact_promotion"],{"merged_head":head,"revision":revision,
                                                       "engineering_tree":tree,"producer_run":42})
            self.assertEqual(result["run_attempt"],2)
            self.assertFalse(result["publication_authorized"])
            self.assertEqual([c.args[1] for c in pin.call_args_list],expected)
        # GitHub can return an empty pull_requests list after a PR is merged.
        unlinked={**producer,"pull_requests":[],"status":"completed","conclusion":"success",
                  "repository":{"id":7,"full_name":"PhysicsQoo/QuPRS"},
                  "head_repository":{"full_name":"PhysicsQoo/QuPRS"}}
        with patch("prepare_admitted_release.api",side_effect=[[pr],
                 {"total_count":1,"workflow_runs":[unlinked]},jobs,earlier,initial]), \
             patch("prepare_admitted_release.run",return_value=tree.encode()), \
             patch("prepare_admitted_release.successful_run",return_value=unlinked), \
             patch("prepare_admitted_release.resolve_artifact_pin",return_value={"run_id":42}):
            self.assertEqual(discover_candidate("0.18.3",head)["run_attempt"],2)
        with patch("prepare_admitted_release.api",side_effect=[[pr],
                 {"total_count":2,"workflow_runs":[unlinked,{**unlinked,"id":43}]}]), \
             patch("prepare_admitted_release.run",return_value=tree.encode()), \
             self.assertRaisesRegex(ValueError,"ambiguous unlinked release producer"):
            discover_candidate("0.18.3",head)
        for prs,trees,exception in (([],[tree,tree],FileNotFoundError),
                                     ([pr,pr],[tree,tree],ValueError),
                                     ([pr],[tree,"d"*40],FileNotFoundError)):
            with patch("prepare_admitted_release.api",return_value=prs), \
                 patch("prepare_admitted_release.run",side_effect=[x.encode() for x in trees]), \
                 self.assertRaises(exception):
                discover_candidate("0.18.3",head)
        for missing,exception in ((True,FileNotFoundError),(False,ValueError)):
            with patch("prepare_admitted_release.api",side_effect=[[pr],found,jobs,earlier,initial]), \
                 patch("prepare_admitted_release.run",return_value=tree.encode()), \
                 patch("prepare_admitted_release.successful_run",return_value=producer), \
                 patch("prepare_admitted_release.resolve_artifact_pin",
                       side_effect=None if missing else ValueError("invalid artifact metadata"),
                       return_value=None), self.assertRaises(exception):
                discover_candidate("0.18.3",head)



    def test_candidate_upload_pin_uses_current_step_outputs(self):
        import os
        from prepare_release_candidate import uploaded_pin
        env={"GITHUB_RUN_ID":"42","BINDING_ARTIFACT_ID":"18",
             "BINDING_ARTIFACT_DIGEST":"d"*64}
        with patch.dict(os.environ,env), patch("prepare_release_candidate.resolve_artifact_pin") as lookup:
            self.assertEqual(uploaded_pin(42,"binding"),
                             {"artifact_id":18,"run_id":42,"zip_sha256":"d"*64})
            with self.assertRaises(ValueError):
                uploaded_pin(43,"binding")
            for key,value in (("BINDING_ARTIFACT_ID","0"),("BINDING_ARTIFACT_ID",""),
                              ("BINDING_ARTIFACT_DIGEST","bad"),("BINDING_ARTIFACT_DIGEST","")):
                with patch.dict(os.environ,{key:value}),self.assertRaises(ValueError):
                    uploaded_pin(42,"binding")
            lookup.assert_not_called()

    def test_delivery_plan_distinguishes_unpublished_same_version_from_release(self):
        import os
        from prepare_release_candidate import plan
        from subprocess import CalledProcessError
        version="0.18.3"; revision="a"*40; tree="b"*40; base="c"*40
        official={"tag_name":"v"+version,"draft":False,"prerelease":False}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); event=root/"event.json"; output=root/"output"
            event.write_text(json.dumps({"pull_request":{"base":{"sha":base}}}))
            for base_version, anchor, release, expected in (
                ("0.18.3","0.18.2",None,True),
                ("0.18.2","0.18.2",None,True),
                ("0.18.3","0.18.2",official,False),
                ("0.18.3","0.18.2",{**official,"draft":True},True),
                ("0.18.3","0.18.2",{**official,"prerelease":True},True),
                ("0.18.3","0.18.3",None,False),
            ):
                with self.subTest(base=base_version,anchor=anchor,release=release), \
                     patch.dict(os.environ,{"GITHUB_EVENT_PATH":str(event),"GITHUB_OUTPUT":str(output)}), \
                     patch("prepare_release_candidate.identity",return_value=(version,revision,tree)), \
                     patch("prepare_release_candidate.approval",return_value={"version":anchor}), \
                     patch("prepare_release_candidate.git",return_value='[workspace.package]\nversion="'+base_version+'"'), \
                     patch("prepare_release_candidate.optional_api",return_value=release) as lookup, \
                     patch("prepare_release_candidate.select_browser",return_value=42) as browser:
                    output.write_text("")
                    plan()
                    self.assertEqual(output.read_text(), "delivery="+str(expected).lower()+"\nbrowser_run="+("42" if expected else "")+"\n")
                    if anchor==version:
                        lookup.assert_not_called()
                    else:
                        lookup.assert_called_once_with("releases/tags/v"+version)
                    if expected:
                        browser.assert_called_once_with(revision)
                    else:
                        browser.assert_not_called()
            for bad in ({**official,"tag_name":"source-v"+version}, {**official,"draft":"false"}):
                with patch.dict(os.environ,{"GITHUB_EVENT_PATH":str(event),"GITHUB_OUTPUT":str(output)}), \
                     patch("prepare_release_candidate.identity",return_value=(version,revision,tree)), \
                     patch("prepare_release_candidate.approval",return_value={"version":"0.18.2"}), \
                     patch("prepare_release_candidate.git",return_value='[workspace.package]\nversion="0.18.3"'), \
                     patch("prepare_release_candidate.optional_api",return_value=bad), \
                     patch("prepare_release_candidate.select_browser") as browser,self.assertRaises(ValueError):
                    plan()
                    browser.assert_not_called()
            with patch.dict(os.environ,{"GITHUB_EVENT_PATH":str(event),"GITHUB_OUTPUT":str(output)}), \
                 patch("prepare_release_candidate.identity",return_value=(version,revision,tree)), \
                 patch("prepare_release_candidate.approval",return_value={"version":"0.18.2"}), \
                 patch("prepare_release_candidate.git",return_value='[workspace.package]\nversion="0.18.3"'), \
                 patch("prepare_release_candidate.optional_api",side_effect=CalledProcessError(1,"gh api")), \
                 patch("prepare_release_candidate.select_browser") as browser,self.assertRaises(CalledProcessError):
                plan()
                browser.assert_not_called()

    def test_same_version_promotion_without_delivery_blocks_tag(self):
        from prepare_admitted_release import discover_candidate,stage_tag_candidate,require_release_ready
        head="a"*40;revision="b"*40;tree="c"*40
        branch={"ref":"dev","sha":revision,"repo":{"id":7,"full_name":"PhysicsQoo/QuPRS"}}
        target={"ref":"main","repo":{"id":7,"full_name":"PhysicsQoo/QuPRS"}}
        pr={"number":377,"merged_at":"2026-12-04","merge_commit_sha":head,"head":branch,"base":target}
        producer={"id":42,"path":".github/workflows/release-ready-main.yml","event":"pull_request",
                  "head_branch":"dev","head_sha":revision,"repository":{"id":7},
                  "pull_requests":[pr],"run_attempt":1,"status":"completed","conclusion":"success"}
        found={"total_count":1,"workflow_runs":[producer]}
        required={"name":"Release-Ready / Required","status":"completed","conclusion":"success","run_id":42}
        delivery={"name":"Release-Ready / Delivery candidate","status":"completed","conclusion":"skipped","run_id":42}
        def inventory(*rows):
            return {"total_count":len(rows),"jobs":list(rows)}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);out=root/"out"
            def discover(*args):
                return discover_candidate("0.18.3",head)
            with patch("prepare_admitted_release.api",side_effect=[[pr],found,inventory(required,delivery)]), \
                 patch("prepare_admitted_release.run",return_value=tree.encode()), \
                 patch("prepare_admitted_release.successful_run",return_value=producer), \
                 patch("prepare_admitted_release.admit_signed_candidate",side_effect=discover), \
                 patch("prepare_admitted_release.resolve_artifact_pin") as pin:
                with self.assertRaisesRegex(FileNotFoundError,"Release-Ready candidate required before Tag"):
                    stage_tag_candidate({"version":"0.18.2"},"0.18.3",head,out,root)
                pin.assert_not_called()
                self.assertFalse(out.exists())
        r={"producer_run":42,"revision":revision,"browser_producer_run":42,
           "source_relink_run":42,"final_smoke_run":42}
        for bad in (inventory(required,{**delivery,"conclusion":"failure"}),
                    inventory(required,{**delivery,"conclusion":"cancelled"}),
                    inventory(required,{**delivery,"status":"in_progress"}),
                    inventory(required,{**delivery,"run_id":41}),
                    inventory({**required,"conclusion":"failure"},delivery),
                    inventory(required),inventory(required,delivery,delivery),
                    {"total_count":3,"jobs":[required,delivery]}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                require_release_ready(r,producer,jobs=bad,allow_delivery_skip=True)
        # The current Required check is the existing final delivery job.
        matrices={**required,"name":"Release-Ready / Matrices"}
        summary={"name":"Emit exact review-only Stable Request pins",
                 "status":"completed","conclusion":"success"}
        final={**required,"steps":[summary]}
        self.assertEqual(require_release_ready(r,producer,jobs=inventory(matrices,final)),42)
        # GitHub can dynamically associate an old run with the new dev PR;
        # immutable run head SHA and exact original promotion still control.
        mutable={**producer,"repository":{"id":7,"full_name":"PhysicsQoo/QuPRS"},
                 "head_repository":{"id":7,"full_name":"PhysicsQoo/QuPRS"},
                 "pull_requests":[{**pr,"number":999,"head":{**branch,"sha":"d"*40}}]}
        self.assertEqual(require_release_ready(r,mutable,jobs=inventory(matrices,final),exact_promotion=True),42)
        with self.assertRaises(ValueError):
            require_release_ready(r,mutable,jobs=inventory(matrices,final))
        for bad in (inventory(matrices,required),
                    inventory(matrices,{**final,"steps":[{**summary,"conclusion":"skipped"}]}),
                    inventory({**matrices,"conclusion":"failure"},final),
                    inventory(matrices,final,delivery)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                require_release_ready(r,producer,jobs=bad)
        # Existing strict callers must never admit skipped delivery.
        with self.assertRaises(ValueError):
            require_release_ready(r,producer,jobs=inventory(required,delivery))
        with self.assertRaises(ValueError):
            require_release_ready(r,{**producer,"conclusion":"failure"},
                                  jobs=inventory(required,delivery),allow_delivery_skip=True)

    def test_delivery_attempt_preserves_original_execution(self):
        from prepare_admitted_release import original_delivery_attempt
        producer={"id":42,"run_attempt":4}
        job={"name":"Release-Ready / Delivery candidate","run_id":42,
             "status":"completed","conclusion":"success","run_attempt":4,"id":400,
             "started_at":"2026-12-03T22:41:51Z","completed_at":"2026-12-03T22:49:27Z",
             "runner_name":"runner-1"}
        inherited={**job,"run_attempt":3,"id":300}
        failed={**job,"run_attempt":2,"conclusion":"skipped"}
        inventory=lambda row: {"total_count":1,"jobs":[row]}
        with patch("prepare_admitted_release.api",side_effect=[inventory(inherited),inventory(failed)]) as api:
            self.assertEqual(original_delivery_attempt(producer,job),3)
            self.assertEqual([c.args[0] for c in api.call_args_list],
                             ["actions/runs/42/attempts/3/jobs?per_page=100",
                              "actions/runs/42/attempts/2/jobs?per_page=100"])
        with patch("prepare_admitted_release.api",return_value=inventory({**inherited,"started_at":"different"})):
            self.assertEqual(original_delivery_attempt(producer,job),4)
        for bad in ({"total_count":2,"jobs":[inherited]},inventory({**inherited,"run_id":41}),
                    {"total_count":2,"jobs":[inherited,inherited]}):
            with patch("prepare_admitted_release.api",return_value=bad),self.assertRaises(ValueError):
                original_delivery_attempt(producer,job)
        with patch("prepare_admitted_release.api") as api:
            self.assertEqual(original_delivery_attempt(producer,{**job,"run_attempt":1}),1)
            api.assert_not_called()

    def test_tag_is_authority_not_historical_artifact_availability(self):
        from prepare_admitted_release import stage_tag_candidate, CandidateUnavailable
        previous={"version":"0.18.2"}; version="0.18.3"; head="a"*40
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); out=root/"out"
            with patch("prepare_admitted_release.admit_signed_candidate",return_value=({},{})) as admit, \
                 patch("prepare_admitted_release.write_admitted_metadata",return_value="a"*64), \
                 patch("prepare_admitted_release.ensure_public_source") as public:
                self.assertEqual(stage_tag_candidate(previous,version,head,out,root),"a"*64)
                admit.assert_called_once_with(previous,version,head,out,root)
                public.assert_not_called()
            for reason in ("no promotion","different tree","missing","expired","download digest mismatch"):
                def missing(*args):
                    out.mkdir()
                    (out/"partial").write_bytes(b"partial")
                    raise CandidateUnavailable(reason)
                with self.subTest(reason=reason), \
                     patch("prepare_admitted_release.admit_signed_candidate",side_effect=missing), \
                     patch("prepare_admitted_release.ensure_public_source") as public:
                    with self.assertRaisesRegex(CandidateUnavailable,"Release-Ready candidate required before Tag"):
                        stage_tag_candidate(previous,version,head,out,root)
                    (out/"partial").unlink()
                    out.rmdir()
                    public.assert_not_called()
            for error in (ValueError("contradictory metadata"),OSError("network"),FileNotFoundError("gh executable")):
                with patch("prepare_admitted_release.admit_signed_candidate",side_effect=error), \
                     self.assertRaises(type(error)):
                    stage_tag_candidate(previous,version,head,out,root)
            with patch("prepare_admitted_release.admit_signed_candidate",side_effect=ValueError("invalid signed Tag")), \
                 self.assertRaises(ValueError):
                stage_tag_candidate(previous,version,head,out,root)
            with patch("prepare_admitted_release.prepare",return_value="b"*64) as legacy:
                self.assertEqual(stage_tag_candidate(previous,previous["version"],head,out,root),"b"*64)
                legacy.assert_called_once_with(previous,out,root,stage_only=True)

    def test_archive_retries_and_classifies_real_cache_misses(self):
        from prepare_admitted_release import archive, CandidateUnavailable
        from subprocess import CompletedProcess, CalledProcessError, TimeoutExpired
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("fixture","verified")
        data=buf.getvalue()
        pin={"artifact_id":7,"run_id":42,"zip_sha256":sha(data)}
        meta={"id":7,"workflow_run":{"id":42},"expired":False,"digest":"sha256:"+sha(data)}
        def response(code=0,error=b"",body=data):
            def call(args,**kwargs):
                kwargs["stdout"].write(body)
                return CompletedProcess(args,code,stderr=error)
            return call
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for error in (None,{**meta,"expired":True}):
                with patch("prepare_admitted_release.optional_api",return_value=error), \
                     patch("prepare_admitted_release.subprocess.run") as download,self.assertRaises(CandidateUnavailable):
                    archive(pin,root,"fixture")
                download.assert_not_called()
            with patch("prepare_admitted_release.optional_api",return_value=meta), \
                 patch("prepare_admitted_release.subprocess.run",side_effect=response(body=b"corrupt")) as download, \
                 patch("prepare_admitted_release.time.sleep"),self.assertRaises(CandidateUnavailable):
                archive(pin,root,"fixture")
            self.assertEqual(download.call_count,3)
            self.assertFalse((root/"fixture.zip").exists())
            with patch("prepare_admitted_release.optional_api",return_value=meta), \
                 patch("prepare_admitted_release.subprocess.run",side_effect=response(1,b"gh: gone (HTTP 410)")) as download, \
                 patch("prepare_admitted_release.time.sleep"),self.assertRaises(CandidateUnavailable):
                archive(pin,root,"fixture")
            self.assertEqual(download.call_count,3)
            for code,error in ((403,b"gh: denied (HTTP 403)"),(503,b"gh: unavailable (HTTP 503)")):
                with patch("prepare_admitted_release.optional_api",return_value=meta), \
                     patch("prepare_admitted_release.subprocess.run",side_effect=response(1,error)) as download, \
                     patch("prepare_admitted_release.time.sleep"),self.assertRaises(CalledProcessError):
                    archive(pin,root,"fixture")
                self.assertEqual(download.call_count,1 if code==403 else 3)
            calls=[response(0,body=b"corrupt"),response()]
            def recover(*args,**kwargs):
                return calls.pop(0)(*args,**kwargs)
            with patch("prepare_admitted_release.optional_api",return_value=meta), \
                 patch("prepare_admitted_release.subprocess.run",side_effect=recover) as download, \
                 patch("prepare_admitted_release.time.sleep"):
                with archive(pin,root,"fixture") as z:
                    self.assertEqual(z.read("fixture"),b"verified")
            self.assertEqual(download.call_count,2)

    def test_github_release_only_missing_assets_and_rejects_conflicts(self):
        from prepare_admitted_release import reconcile_github_release_assets
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"one.whl").write_bytes(b"one")
            (root/"two.crate").write_bytes(b"two")
            row={"name":"one.whl","digest":"sha256:"+sha(b"one")}
            release={"tag_name":"v0.18.3","assets":[row]}
            self.assertEqual(reconcile_github_release_assets(release,"v0.18.3",root),["two.crate"])
            complete={**release,"assets":[row,{"name":"two.crate","digest":"sha256:"+sha(b"two")}]}
            self.assertEqual(reconcile_github_release_assets(complete,"v0.18.3",root),[])
            for bad in ({**release,"tag_name":"v0.18.2"},
                        {**release,"assets":[{**row,"digest":"sha256:"+sha(b"wrong")}]},
                        {**release,"assets":[row,row]},
                        {**release,"assets":[{**row,"name":"unknown"}]}):
                with self.assertRaises(ValueError):
                    reconcile_github_release_assets(bad,"v0.18.3",root)

    def test_candidate_replay_uses_exact_pins_and_remains_unauthorized(self):
        from prepare_admitted_release import replay_candidate
        version="0.18.3";revision="a"*40;tree="b"*40
        names=("request","delivery","binding","source","relink","crate","sdist")
        pins={n:{"artifact_id":i+1,"zip_sha256":sha(n.encode()),"run_id":42}
              for i,n in enumerate(names)}
        found={"version":version,"revision":revision,"engineering_tree":tree,"producer_run":42,
               "pins":pins,"distribution_authorized":False,"publication_authorized":False}
        request={"status":"RELEASE_REQUEST_CANDIDATE_ONLY","version":version,"revision":revision,
                 "dev_revision":revision,"engineering_tree":tree,
                 **{k:42 for k in ("producer_run","final_smoke_run","source_relink_run","native_relink_run")},
                 "inputs":{n:{k:pins[n][k] for k in ("artifact_id","zip_sha256")}
                           for n in ("binding","source","relink")},
                 "distribution_authorized":False,"publication_authorized":False}
        prefix="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.3/"
        delivery={"delivery":{"source_url":prefix+"quprs-v0.18.3-source-only-candidate.tar.gz",
                              "guide_url":prefix+"quprs-v0.18.3-source-delivery.zip",
                              "guide_sha256":"c"*64,"external_relink_delta_sha256":"d"*64},
                  "browser":{"sha256":"e"*64}}
        def zipped(name,data):
            raw=io.BytesIO()
            with zipfile.ZipFile(raw,"w") as z:
                z.writestr(name,encode(data))
            return zipfile.ZipFile(raw)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch("prepare_admitted_release.archive",side_effect=[
                    zipped("v0.18.3-release-request-candidate.json",request),
                    zipped("final-delivery-candidate.json",delivery)]), \
                 patch("prepare_admitted_release.collect_inputs") as collect, \
                 patch("release_delivery.check_receipt"), \
                 patch("release_delivery.stage_delivery") as stage:
                draft=replay_candidate(found,root/"out",root)
                self.assertEqual(draft["request"]["sha256"],sha(encode(request)))
                self.assertFalse(draft["publication_authorized"])
                self.assertEqual(draft["license_review"],"PENDING")
                self.assertEqual(collect.call_args.kwargs["candidate_pins"],pins)
                self.assertTrue(stage.call_args.kwargs["review_only"])
            for bad in ({**request,"revision":"f"*40},
                        {**request,"publication_authorized":True},
                        {**request,"inputs":{**request["inputs"],"source":{"artifact_id":99}}}):
                with patch("prepare_admitted_release.archive",return_value=zipped(
                        "v0.18.3-release-request-candidate.json",bad)), \
                     patch("prepare_admitted_release.collect_inputs") as collect, \
                     self.assertRaises(ValueError):
                    replay_candidate(found,root/"rejected",root)
                collect.assert_not_called()
            with self.assertRaises(ValueError):
                replay_candidate({**found,"distribution_authorized":True},root/"rejected",root)



class PublicSourceDeliveryTests(unittest.TestCase):
    def test_post_publication_readback_retries_only_transient_failure(self):
        import urllib.error
        from prepare_admitted_release import readback_public_source
        url="https://example.invalid/source"
        digest=sha(b"source")
        delays=[2,4,8,16,30,60]
        def error(code):
            return urllib.error.HTTPError(url,code,"fixture",None,None)
        for failures in (0,1,5,6):
            with patch("prepare_admitted_release.source_delivery",side_effect=[error(404)]*failures+[None]) as get, \
                 patch("prepare_admitted_release.time.sleep") as sleep:
                readback_public_source(url,digest)
                self.assertEqual(get.call_count,failures+1)
                self.assertEqual([c.args[0] for c in sleep.call_args_list],delays[:failures])
        for failure,count in ((error(404),7),(error(503),7),(TimeoutError(),7),
                              (error(401),1),(error(403),1),(ValueError("public source delivery digest mismatch"),1)):
            with patch("prepare_admitted_release.source_delivery",side_effect=failure) as get, \
                 patch("prepare_admitted_release.time.sleep") as sleep,self.assertRaises(type(failure)):
                readback_public_source(url,digest)
            self.assertEqual(get.call_count,count)
            self.assertEqual([c.args[0] for c in sleep.call_args_list],delays[:count-1])

    def test_approved_source_publish_reuses_or_creates_without_overwriting(self):
        import os
        import urllib.error
        from prepare_admitted_release import ensure_public_source
        version="0.18.4-rc.2";head="a"*40;tag="source-v"+version
        name=f"quprs-v{version}-source-only-candidate.tar.gz"
        guide=f"quprs-v{version}-source-delivery.zip"
        prefix=f"https://github.com/PhysicsQoo/QuPRS/releases/download/{tag}/"
        a={"version":version,"distribution_authorized":True,"publication_authorized":True,
           "license_review":"PASS","corresponding_source_review":"PASS","relink_review":"PASS",
           "source_delivery_url":prefix+name,"source_guide_url":prefix+guide,
           "delivery":{"guide_sha256":sha(b"guide")}}
        r={"source_archive":{"name":name,"sha256":sha(b"source")}}
        env={"GITHUB_REPOSITORY":"PhysicsQoo/QuPRS","GITHUB_REF":"refs/tags/v"+version,"GITHUB_SHA":head}
        def row(n,data):
            return {"name":n,"digest":"sha256:"+sha(data),"state":"uploaded","browser_download_url":prefix+n}
        full_release={"tag_name":tag,"draft":False,"prerelease":True,"assets":[row(name,b"source"),row(guide,b"guide")]}
        ref={"object":{"type":"commit","sha":head}}
        release={**full_release,"assets":[row(name,b"source")]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,env):
            root=Path(tmp);(root/name).write_bytes(b"source");(root/guide).write_bytes(b"guide")
            for existing,existing_ref,expected in ((full_release,ref,[]),(None,None,["create"]),
                    (release,ref,["upload"]),({**release,"draft":True,"target_commitish":head},None,["upload","edit"])):
                events=[]
                def command(*args):
                    if args[0]=="git":
                        return head.encode()
                    events.append(args[2])
                    self.assertNotIn("--clobber",args)
                    if args[2]=="create":
                        self.assertIn(head,args)
                    if args[2]=="upload":
                        self.assertEqual(args[:5],("gh","release","upload",tag,str(root/guide)))
                def download(url,digest):
                    events.append("GET")
                with self.subTest(expected=expected), \
                     patch("prepare_admitted_release.run",side_effect=command), \
                     patch("prepare_admitted_release.source_delivery",side_effect=download) as get, \
                     patch("prepare_admitted_release.optional_api",side_effect=[existing,existing_ref]), \
                     patch("prepare_admitted_release.api",side_effect=[full_release,ref]) as api:
                    ensure_public_source(a,r,root)
                    self.assertEqual(events,expected+["GET","GET"])
                    self.assertEqual(get.call_count,2)
                    self.assertEqual(api.call_count,2 if expected else 0)
            for bad in ({**a,"publication_authorized":False},{**a,"license_review":"PENDING"},
                        {**a,"source_delivery_url":"https://example.invalid/source"}):
                with patch("prepare_admitted_release.run",return_value=head.encode()) as run, \
                     patch("prepare_admitted_release.optional_api") as api,self.assertRaises(ValueError):
                    ensure_public_source(bad,r,root)
                api.assert_not_called()
            for bad_ref,bad_release in (({"object":{"type":"commit","sha":"b"*40}},release),
                  (ref,{**release,"assets":[{**row(name,b"source"),"digest":"sha256:"+"0"*64}]}),
                  (ref,{**release,"assets":[{**row(name,b"source"),"state":"starter"}]}),
                  (ref,{**release,"assets":[{**row(name,b"source"),"browser_download_url":prefix+guide}]}),
                  (ref,{**release,"assets":[row(name,b"source"),row(name,b"source")]}),
                  (ref,{**release,"prerelease":False})):
                with patch("prepare_admitted_release.run",return_value=head.encode()) as run, \
                     patch("prepare_admitted_release.source_delivery") as get, \
                     patch("prepare_admitted_release.optional_api",side_effect=[bad_release,bad_ref]),self.assertRaises(ValueError):
                    ensure_public_source(a,r,root)
                self.assertEqual(run.call_count,1)
                get.assert_not_called()
            # A matching, fully uploaded asset with a transient 404 is not missing.
            transient=urllib.error.HTTPError(prefix,404,"Not Found",None,None)
            with patch("prepare_admitted_release.run",return_value=head.encode()) as run, \
                 patch("prepare_admitted_release.source_delivery",side_effect=[transient]*5+[None,None]) as get, \
                 patch("prepare_admitted_release.time.sleep") as sleep, \
                 patch("prepare_admitted_release.optional_api",side_effect=[full_release,ref]):
                ensure_public_source(a,r,root)
                self.assertEqual(run.call_count,1)
                self.assertEqual(get.call_count,7)
                self.assertEqual(sum(c.args[0] for c in sleep.call_args_list),60)
            (root/guide).write_bytes(b"changed")
            with patch("prepare_admitted_release.run",return_value=head.encode()) as run, \
                 patch("prepare_admitted_release.optional_api") as api, \
                 patch("prepare_admitted_release.source_delivery") as get,self.assertRaisesRegex(ValueError,"staged source digest"):
                ensure_public_source(a,r,root)
            self.assertEqual(run.call_count,1)
            api.assert_not_called()
            get.assert_not_called()



class SignedScopeAdmissionTests(unittest.TestCase):
    def test_only_local_version_changes_are_allowed(self):
        from prepare_admitted_release import require_unchanged_distribution_scope
        old=b'[[package]]\nname="quprs"\nversion="0.18.2"\n[[package]]\nname="dep"\nversion="1.0.0"\nsource="registry+test"\n'
        new=old.replace(b"0.18.2",b"0.18.3")
        changed=b"rust/Cargo.lock\0"
        with patch("prepare_admitted_release.run",side_effect=[changed,old,new]):
            require_unchanged_distribution_scope("old","new","0.18.2","0.18.3")
        with patch("prepare_admitted_release.run",side_effect=[changed,old,new.replace(b"1.0.0",b"2.0.0")]),self.assertRaises(ValueError):
            require_unchanged_distribution_scope("old","new","0.18.2","0.18.3")
        for path in (b"NOTICE.md\0",b"rust/web/Cargo.toml\0",b"src/QuPRS/utils/gpmc-release.txt\0",b"scripts/web/rawmocs-release.json\0"):
            with patch("prepare_admitted_release.run",return_value=path),self.assertRaises(ValueError):
                require_unchanged_distribution_scope("old","new","0.18.2","0.18.3")
        with patch("prepare_admitted_release.run",return_value=b"rust/quprs/src/wmc.rs\0"):
            require_unchanged_distribution_scope("old","new","0.18.2","0.18.3")

    def test_explicit_signed_current_review_pin_and_fail_closed(self):
        from prepare_admitted_release import current_tag_review,bind_current_review
        review={"promotion":"a"*40,"delivery_sha256":"b"*64,"producer_run":42}
        message=("QuPRS v0.18.8\n\nQuPRS-Reviewed-Delivery-SHA256: "+"b"*64+
                 "\nQuPRS-Reviewed-Promotion: "+"a"*40+"\nQuPRS-Reviewed-Run: 42\n").encode()
        with patch("prepare_admitted_release.run",return_value=message):
            self.assertEqual(current_tag_review("0.18.8"),review)
        for invalid in (message+message, message.replace(b"b"*64,b"bad")):
            with patch("prepare_admitted_release.run",return_value=invalid),self.assertRaises(ValueError):
                current_tag_review("0.18.8")
        a={"delivery":{"sha256":"b"*64},"publisher_files":{}}
        with patch("prepare_admitted_release.run",return_value=b"" ):
            bind_current_review(a,{"revision":"c"*40},"d"*40,review)
        self.assertEqual(a["current_review"],review)
        with self.assertRaisesRegex(ValueError,"delivery digest mismatch"):
            bind_current_review(a,{"revision":"c"*40},"d"*40,{**review,"delivery_sha256":"f"*64})
        with patch("prepare_admitted_release.run",return_value=b"NOTICE.md\n"),self.assertRaisesRegex(ValueError,"unadmitted source change"):
            bind_current_review(a,{"revision":"c"*40},"d"*40,review)

    def test_existing_release_gate_reuses_only_exact_publisher_repair(self):
        from prepare_admitted_release import verify_publisher_repair
        head,base,revision="a"*40,"b"*40,"c"*40
        repo={"full_name":"PhysicsQoo/QuPRS"}
        event={"pull_request":{"body":"QuPRS-Reviewed-Run: 42\n","head":{"ref":"dev","sha":head,"repo":repo},
                               "base":{"ref":"main","sha":base,"repo":repo}}}
        found={"revision":revision,"producer_run":42,"engineering_tree":"d"*40}
        version=b'[workspace.package]\nversion="0.18.8"\n'
        with patch("prepare_admitted_release.discover_candidate",return_value=found) as discover, \
             patch("prepare_admitted_release.run",side_effect=[version,b"scripts/prepare_admitted_release.py\n.github/workflows/release-ready-main.yml\n"]):
            verify_publisher_repair("0.18.8",head,event)
            discover.assert_called_once_with("0.18.8",base,42)
        for forbidden in (b"NOTICE.md\n",b"rust/quprs/src/lib.rs\n",b""):
            with patch("prepare_admitted_release.discover_candidate",return_value=found), \
                 patch("prepare_admitted_release.run",side_effect=[version,forbidden]),self.assertRaises(ValueError):
                verify_publisher_repair("0.18.8",head,event)
        with patch("prepare_admitted_release.discover_candidate") as discover, \
             patch("prepare_admitted_release.run",return_value=version),self.assertRaises(ValueError):
            verify_publisher_repair("0.18.9",head,event)
        discover.assert_not_called()

    def test_signed_tag_rejects_wrong_source_and_signature(self):
        import os
        from prepare_admitted_release import signed_tag
        head="a"*40;obj="b"*40;tag="v0.18.3"
        ref={"object":{"type":"tag","sha":obj}}
        meta={"sha":obj,"tag":tag,"object":{"type":"commit","sha":head},
              "verification":{"verified":True,"reason":"valid"}}
        main={"object":{"sha":head}}
        event={"ref":"refs/tags/"+tag,
               "repository":{"full_name":"PhysicsQoo/QuPRS","owner":{"id":42}},
               "sender":{"id":42}}
        with tempfile.TemporaryDirectory() as tmp:
            event_path=Path(tmp)/"event.json"
            event_path.write_bytes(encode(event))
            env={"GITHUB_REPOSITORY":"PhysicsQoo/QuPRS","GITHUB_EVENT_NAME":"push",
                 "GITHUB_REF":"refs/tags/"+tag,"GITHUB_SHA":head,
                 "GITHUB_EVENT_PATH":str(event_path),"GITHUB_ACTOR_ID":"42"}
            with patch.dict(os.environ,env),patch("prepare_admitted_release.run",return_value=obj.encode()):
                with patch("prepare_admitted_release.api",side_effect=[ref,meta,main]):
                    self.assertEqual(signed_tag("0.18.3",head),obj)
                for changed in ({**meta,"verification":{"verified":False,"reason":"invalid"}},
                                {**meta,"object":{"type":"commit","sha":"c"*40}}):
                    with patch("prepare_admitted_release.api",side_effect=[ref,changed,main]),self.assertRaises(ValueError):
                        signed_tag("0.18.3",head)
                with patch.dict(os.environ,{"GITHUB_EVENT_NAME":"workflow_dispatch"}),self.assertRaises(ValueError):
                    signed_tag("0.18.3",head)
                with patch.dict(os.environ,{"GITHUB_ACTOR_ID":"43"}),self.assertRaisesRegex(ValueError,"repository owner"):
                    signed_tag("0.18.3",head)
                event_path.write_bytes(encode({**event,"sender":{"id":43}}))
                with self.assertRaisesRegex(ValueError,"repository owner"):
                    signed_tag("0.18.3",head)


    def test_automatic_authority_only_after_scope_and_replay(self):
        from prepare_admitted_release import admit_signed_candidate
        head="a"*40;anchor="b"*40;obj="c"*40;old_obj="d"*40
        previous={"version":"0.18.2"}
        ref={"object":{"type":"tag","sha":old_obj}}
        old={"sha":old_obj,"tag":"v0.18.2","object":{"type":"commit","sha":anchor},
             "verification":{"verified":True,"reason":"valid"}}
        r={"version":"0.18.3","revision":"f"*40}
        draft={"version":"0.18.3","request":{"sha256":sha(encode(r))},
               "crate":{"sha256":"e"*64,"rust_toolchain":"1.100.0"},
               "delivery":{"sha256":"e"*64,"guide_sha256":"e"*64,"browser_sha256":"e"*64,
                           "browser_source_revision":anchor,"external_relink_delta_sha256":"e"*64},
               "input_runs":{"binding":42,"source":42,"relink":42},"publisher_files":{},
               "source_delivery_url":"https://example.invalid/source","source_guide_url":"https://example.invalid/guide",
               "license_review":"PENDING","corresponding_source_review":"PENDING","relink_review":"PENDING",
               "distribution_authorized":False,"publication_authorized":False,"review_reference":""}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);out=root/"out";(out/"source").mkdir(parents=True)
            (out/"source"/"release-request.json").write_bytes(encode(r))
            with patch("prepare_admitted_release.signed_tag",return_value=obj), \
                 patch("prepare_admitted_release.api",side_effect=[ref,old]), \
                 patch("prepare_admitted_release.run",return_value=encode(previous)), \
                 patch("prepare_admitted_release.subprocess.run"), \
                 patch("prepare_admitted_release.require_unchanged_distribution_scope") as scope, \
                 patch("prepare_admitted_release.discover_candidate",return_value={"version":"0.18.3","exact_promotion":{"merged_head":head}}) as discover, \
                 patch("prepare_admitted_release.replay_candidate",return_value=dict(draft)) as replay, \
                 patch("prepare_admitted_release.check_tree") as check:
                approved,request=admit_signed_candidate(previous,"0.18.3",head,out,root)
                scope.assert_called_once_with(anchor,head,"0.18.2","0.18.3")
                discover.assert_called_once_with("0.18.3",head)
                replay.assert_called_once()
                check.assert_called_once()
                self.assertEqual(check.call_args.kwargs,{"exact_promotion":{"merged_head":head}})
                self.assertEqual(request,r)
                self.assertTrue(approved["publication_authorized"])
                self.assertIn(obj,approved["review_reference"])
            review={"promotion":anchor,"delivery_sha256":draft["delivery"]["sha256"],"producer_run":42}
            with patch("prepare_admitted_release.current_tag_review",return_value=review), \
                 patch("prepare_admitted_release.signed_tag",return_value=obj), \
                 patch("prepare_admitted_release.require_unchanged_distribution_scope") as scope, \
                 patch("prepare_admitted_release.discover_candidate",return_value={"exact_promotion":{"merged_head":anchor}}) as discover, \
                 patch("prepare_admitted_release.replay_candidate",return_value=dict(draft)), \
                 patch("prepare_admitted_release.run",return_value=b""), \
                 patch("prepare_admitted_release.check_tree") as check:
                approved,request=admit_signed_candidate(previous,"0.18.3",head,out,root)
                scope.assert_not_called()
                discover.assert_called_once_with("0.18.3",anchor,42)
                self.assertEqual(approved["current_review"],review)
                self.assertTrue(approved["publication_authorized"])
                self.assertEqual(check.call_args.kwargs,{"exact_promotion":{"merged_head":anchor}})
            with patch("prepare_admitted_release.signed_tag",return_value=obj), \
                 patch("prepare_admitted_release.api",side_effect=[ref,old]), \
                 patch("prepare_admitted_release.run",return_value=encode(previous)), \
                 patch("prepare_admitted_release.subprocess.run"), \
                 patch("prepare_admitted_release.require_unchanged_distribution_scope",side_effect=ValueError("scope changed")), \
                 patch("prepare_admitted_release.replay_candidate") as replay,self.assertRaisesRegex(ValueError,"scope changed"):
                admit_signed_candidate(previous,"0.18.3",head,out,root)
            replay.assert_not_called()
            with patch("prepare_admitted_release.signed_tag",return_value=obj), \
                 patch("prepare_admitted_release.api",side_effect=[ref,old]), \
                 patch("prepare_admitted_release.run",return_value=encode(previous)), \
                 patch("prepare_admitted_release.subprocess.run"), \
                 patch("prepare_admitted_release.require_unchanged_distribution_scope"), \
                 patch("prepare_admitted_release.discover_candidate"), \
                 patch("prepare_admitted_release.replay_candidate",side_effect=ValueError("replay failed")), \
                 patch("prepare_admitted_release.validate_approval") as approve,self.assertRaisesRegex(ValueError,"replay failed"):
                admit_signed_candidate(previous,"0.18.3",head,out,root)
            approve.assert_not_called()

class SquashPublicationScopeTests(unittest.TestCase):
    def test_public_source_step_rechecks_verified_promotion(self):
        from prepare_admitted_release import publish_staged_source

        head="a"*40
        request={"version":"0.18.6","status":"RELEASE_REQUEST_CANDIDATE_ONLY",
                 "distribution_authorized":False,"publication_authorized":False}
        a={"version":"0.18.6","request":{"sha256":sha(encode(request))}}
        proof={"merged_head":head}
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            (out/"native").mkdir()
            (out/"source").mkdir()
            (out/"native"/"stable-request.json").write_bytes(b"admitted")
            (out/"source"/"release-request.json").write_bytes(encode(request))
            (out/"source"/"final-delivery-candidate.json").write_bytes(b"delivery")
            with patch("prepare_admitted_release.approval",side_effect=[a,{"version":"0.18.2"}]), \
                 patch("prepare_admitted_release.os.environ",{"GITHUB_SHA":head}), \
                 patch("prepare_admitted_release.signed_tag") as tag, \
                 patch("prepare_admitted_release.discover_candidate",return_value={"exact_promotion":proof}) as discover, \
                 patch("prepare_admitted_release.check_tree") as check, \
                 patch("release_delivery.check_receipt"), \
                 patch("prepare_admitted_release.ensure_public_source") as public:
                request["engineering_tree"]="tree"
                request_bytes=encode(request)
                a["request"]["sha256"]=sha(request_bytes)
                (out/"source"/"release-request.json").write_bytes(request_bytes)
                publish_staged_source(out,sha(b"admitted"))
                tag.assert_called_once_with("0.18.6",head)
                discover.assert_called_once_with("0.18.6",head)
                check.assert_called_once_with(a,request,exact_promotion=proof)
                public.assert_called_once()

    def test_non_ancestor_requires_bound_exact_promotion(self):
        import subprocess
        from prepare_admitted_release import check_source_scope

        real_run = subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args, data=None):
                return real_run(["git", "-C", tmp, *args], input=data,
                                stdout=subprocess.PIPE, check=True).stdout
            git("init", "-q")
            git("config", "user.name", "QuPRS test fixture")
            git("config", "user.email", "test@example.invalid")
            git("config", "commit.gpgsign", "false")
            Path(tmp, "base.txt").write_text("base\n")
            git("add", "base.txt")
            git("commit", "-qm", "base")
            parent = git("rev-parse", "HEAD").decode().strip()
            Path(tmp, "base.txt").write_text("candidate\n")
            git("commit", "-qam", "dev")
            revision = git("rev-parse", "HEAD").decode().strip()
            tree = git("rev-parse", "HEAD^{tree}").decode().strip()
            head = git("commit-tree", tree, "-p", parent, data=b"squash\n").decode().strip()
            r = {"revision": revision, "engineering_tree": tree, "producer_run": 42}
            verified = {**r, "merged_head": head}
            with patch("prepare_admitted_release.run", side_effect=lambda *cmd: git(*cmd[1:])), \
                 patch("prepare_admitted_release.subprocess.run", side_effect=lambda cmd, **kw: git(*cmd[1:])):
                check_source_scope({"publisher_files": {}}, r, head, exact_promotion=verified)
                for bad in ({**verified, "merged_head": parent},
                            {**verified, "revision": parent},
                            {**verified, "engineering_tree": "f"*40},
                            {**verified, "producer_run": 43}):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        check_source_scope({"publisher_files": {}}, r, head, exact_promotion=bad)
                with self.assertRaises(subprocess.CalledProcessError):
                    check_source_scope({"publisher_files": {}}, r, head)
                with self.assertRaises(ValueError):
                    check_source_scope({"publisher_files": {"unexpected.py": "f"*64}}, r, head,
                                       exact_promotion=verified)
                with self.assertRaisesRegex(ValueError, "signed squash tag differs"):
                    check_source_scope({"publisher_files": {}}, r, parent,
                                       exact_promotion={**verified, "merged_head": parent})
                check_source_scope({"publisher_files": {}}, r, revision)

            # Same original successful squash tree, with only the publisher
            # repaired; original exact candidate and product bytes stay valid.
            import os
            cwd=os.getcwd()
            try:
                os.chdir(tmp)
                git("checkout","--detach",head)
                rel="scripts/prepare_admitted_release.py"
                Path(rel).parent.mkdir();Path(rel).write_bytes(b"publisher repair\n")
                git("add",rel);git("commit","-qm","publisher repair")
                repair=git("rev-parse","HEAD").decode().strip()
                a={"current_review":{"promotion":head,"delivery_sha256":"b"*64},
                   "publisher_files":{rel:sha(Path(rel).read_bytes())}}
                with patch("prepare_admitted_release.run",side_effect=lambda *cmd: git(*cmd[1:])), \
                     patch("prepare_admitted_release.subprocess.run",side_effect=lambda cmd, **kw: git(*cmd[1:])):
                    check_source_scope(a,r,repair,exact_promotion=verified)
                    with self.assertRaises(ValueError):
                        check_source_scope({"publisher_files":a["publisher_files"]},r,repair,exact_promotion=verified)
                    Path("base.txt").write_text("different product\n")
                    git("commit","-qam","product change")
                    bad=git("rev-parse","HEAD").decode().strip()
                    with self.assertRaisesRegex(ValueError,"unadmitted source change"):
                        check_source_scope(a,r,bad,exact_promotion=verified)
            finally:
                os.chdir(cwd)


class BrowserSquashReplayTests(unittest.TestCase):
    def run_stage(self, *, use_automatic=True, signature=True, stale_proof=False, wrong_browser=False, legacy_ancestor=False):
        import os
        import subprocess
        from release_delivery import stage_released_browser
        revision, head, tree = "a" * 40, "b" * 40, "c" * 40
        request = {"revision": revision, "engineering_tree": tree, "producer_run": 42,
                   "source_archive": {"sha256": "d" * 64}}
        raw = json.dumps(request).encode()
        a = {"version": "0.18.6", "publisher_files": {}, "request": {"sha256": sha(raw)},
             "source_delivery_url": "https://example.test/source",
             "source_guide_url": "https://example.test/guide",
             "delivery": {"guide_sha256": "e" * 64}}
        proof = {"revision": revision, "merged_head": head, "engineering_tree": tree,
                 "producer_run": 17 if stale_proof else 42}
        browser = {"name": "site.zip", "source_revision": "f" * 40 if wrong_browser else revision}
        def git(argv, *args, **kwargs):
            if argv == ["git", "rev-parse", "HEAD"]:
                return head + "\n"
            return tree + "\n"
        def ancestry(argv, *args, **kwargs):
            if argv[1:3] == ["merge-base", "--is-ancestor"]:
                if legacy_ancestor:
                    return subprocess.CompletedProcess(argv, 0)
                raise subprocess.CalledProcessError(1, argv)
            raise AssertionError(argv)
        def source_git(*argv):
            if argv[1] == "diff":
                return b""
            return (head if argv[2] == "HEAD" else tree).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "release-request.json").write_bytes(raw)
            (root / "final-delivery-candidate.json").write_text("{}")
            (root / "site.zip").write_bytes(b"site")
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "push" if use_automatic else "workflow_dispatch",
                                         "GITHUB_REPOSITORY": "PhysicsQoo/QuPRS", "GITHUB_REF": "refs/tags/v0.18.6",
                                         "GITHUB_SHA": head}), \
                 patch("prepare_admitted_release.approval",
                       side_effect=lambda p: {"version": "0.18.2"} if p == Path("releases/stable-request.json") else a), \
                 patch("prepare_admitted_release.signed_tag",
                       side_effect=None if signature else ValueError("unsigned")) as signing, \
                 patch("prepare_admitted_release.discover_candidate",
                       return_value={"exact_promotion": proof}) as discovery, \
                 patch("prepare_admitted_release.run", side_effect=source_git), \
                 patch("prepare_admitted_release.source_delivery") as public_source, \
                 patch("release_delivery.subprocess.check_output", side_effect=git), \
                 patch("release_delivery.subprocess.run", side_effect=ancestry), \
                 patch("release_delivery.check_receipt", return_value={"browser": browser}), \
                 patch("release_delivery.check_site", return_value={"index.html": b"exact"}):
                args = (root, root / "staged", root / "admitted.json")
                if legacy_ancestor or (use_automatic and signature and not stale_proof and not wrong_browser):
                    stage_released_browser(*args)
                    self.assertEqual((root / "staged/index.html").read_bytes(), b"exact")
                    if legacy_ancestor:
                        discovery.assert_not_called()
                        signing.assert_not_called()
                    else:
                        discovery.assert_called_once_with("0.18.6", head)
                        signing.assert_called_once_with("0.18.6", head)
                    self.assertEqual(public_source.call_count, 2)
                else:
                    with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                        stage_released_browser(*args)
                    self.assertFalse((root / "staged").exists())
                    public_source.assert_not_called()
                    if not use_automatic or not signature:
                        discovery.assert_not_called()

    def test_bound_squash_admission_stages_exact_browser(self):
        self.run_stage()

    def test_legacy_ancestor_still_stages_without_automatic_dispatch(self):
        self.run_stage(use_automatic=False, legacy_ancestor=True)

    def test_manual_unsigned_mismatched_producer_and_wrong_browser_remain_fail_closed(self):
        for kw in ({"use_automatic": False}, {"signature": False}, {"stale_proof": True},
                   {"wrong_browser": True}):
            with self.subTest(kw=kw):
                self.run_stage(**kw)


if __name__ == "__main__":
    unittest.main()
