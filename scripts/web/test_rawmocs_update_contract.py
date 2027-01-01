#!/usr/bin/env python3
"""Bounded offline future-version contract plus explicit official current-release check."""
import copy
import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("release",ROOT/"scripts/web/rawmocs-release.py")
release=importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

class UpdateContract(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.old=release.load()
        self.paths=["scripts/web/rawmocs-release.json","rust/quprs/Cargo.toml",
                    "rust/Cargo.lock","rust/quprs/Cargo.lock",*release.MIRRORS]
        for n in self.paths:
            p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(ROOT/n,p)
        self.addCleanup(patch.stopall)
        patch.object(release,"ROOT",self.root).start()
        patch.object(release,"PIN",self.root/self.paths[0]).start()

    def snapshot(self):
        return {n:(self.root/n).read_bytes() for n in self.paths}

    def future(self):
        p=copy.deepcopy(self.old)
        old=p["version"]
        major,minor,patchlevel=map(int,old.split("."))
        v=f"{major}.{minor}.{patchlevel+1}"
        p.update(version=v,revision="a"*40,release_id=p["release_id"]+1)
        p["assets"]={n.replace(old,v):{"id":a["id"]+100,"sha256":"b"*64}
                     for n,a in p["assets"].items()}
        return p

    def test_already_current_no_mutation(self):
        before=self.snapshot()
        with patch.object(release,"metadata",return_value=self.old) as lookup,              patch.object(release,"verify_downloads") as fetch,              patch.object(release.subprocess,"run") as cargo:
            release.refresh("latest")
            lookup.assert_called_once_with("latest")
            fetch.assert_not_called();cargo.assert_not_called()
        self.assertEqual(before,self.snapshot())

    def test_plan_only_never_downloads_or_runs_cargo(self):
        before=self.snapshot()
        with patch.object(release,"metadata",return_value=self.future()), patch.object(release,"verify_downloads") as fetch, patch.object(release.subprocess,"run") as cargo:
            plan=release.plan_refresh("latest")
            self.assertNotEqual(plan["base"],plan["candidate"])
            fetch.assert_not_called();cargo.assert_not_called()
        self.assertEqual(before,self.snapshot())

    def test_stale_plan_fails_without_assets_or_mutation(self):
        before=self.snapshot()
        plan={"base":self.future(),"candidate":self.future()}
        with patch.object(release,"verify_downloads") as fetch, patch.object(release.subprocess,"run") as cargo:
            with self.assertRaisesRegex(ValueError,"stale release update plan"):
                release.apply_refresh(plan,self.root/"assets")
            fetch.assert_not_called();cargo.assert_not_called()
        self.assertEqual(before,self.snapshot())

    def test_current_plan_skips_assets_and_cargo(self):
        before=self.snapshot()
        with patch.object(release,"verify_downloads") as fetch, patch.object(release.subprocess,"run") as cargo:
            release.apply_refresh({"base":self.old,"candidate":self.old},self.root/"assets")
            fetch.assert_not_called();cargo.assert_not_called()
        self.assertEqual(before,self.snapshot())

    def test_changed_same_version_or_downgrade_rejected(self):
        altered=copy.deepcopy(self.old);altered["release_id"]+=1
        downgrade=copy.deepcopy(self.old)
        downgrade["version"]="0.0.0"
        downgrade["assets"]={n.replace(self.old["version"],"0.0.0"):a
                             for n,a in downgrade["assets"].items() if n.replace(self.old["version"],"0.0.0") in release.names("0.0.0")}
        for candidate in (altered,downgrade):
            before=self.snapshot()
            with patch.object(release,"metadata",return_value=candidate),                  patch.object(release,"verify_downloads") as fetch:
                with self.assertRaisesRegex(ValueError,"downgrade or changed same-version"):
                    release.refresh("latest")
                fetch.assert_not_called()
            self.assertEqual(before,self.snapshot())

    def test_wheel_manifest_and_review_bind_all_platforms(self):
        p=self.old;v=p["version"]
        if not release.wheel_names(v):
            self.skipTest("pre-wheel release")
        manifest={"schema":1,"version":v,"revision":p["revision"],"platforms":{}}
        for platform in release.WHEEL_PLATFORMS:
            names={"wheel":f"rawmocs-{v}-cp312-cp312-{platform}.whl",
                   "source":f"rawmocs-{v}-{platform}-wheel-source.tar.gz"}
            manifest["platforms"][platform]={k:{"name":n,"sha256":p["assets"][n]["sha256"]} for k,n in names.items()}
        review={"status":"APPROVED_FOR_REDISTRIBUTION","version":v,"revision":p["revision"],
                "scope":"native-wheel-corresponding-source-licenses-relink","review_reference":"test",
                "assets":{n:p["assets"][n]["sha256"] for n in release.wheel_names(v)-{"wheel-review.json"}}}
        release.wheel_contract(p,manifest,review)
        broken=copy.deepcopy(manifest)
        broken["platforms"].pop(release.WHEEL_PLATFORMS[0])
        with self.assertRaisesRegex(ValueError,"wheel manifest identity"):
            release.wheel_contract(p,broken,review)
        broken=copy.deepcopy(review)
        broken["assets"].pop("wheel-distribution.json")
        with self.assertRaisesRegex(ValueError,"wheel review asset"):
            release.wheel_contract(p,manifest,broken)
        broken=copy.deepcopy(manifest)
        broken["platforms"][release.WHEEL_PLATFORMS[0]]["source"]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"wheel manifest asset"):
            release.wheel_contract(p,broken,review)

    def test_cached_official_wheel_hit_and_recovery(self):
        p=copy.deepcopy(self.old)
        v=p["version"];platform="manylinux_2_28_x86_64"
        wheel=f"rawmocs-{v}-cp312-cp312-{platform}.whl"
        wanted=("wheel-distribution.json","wheel-review.json",wheel)
        import hashlib
        payload={n:(b"{}" if n.endswith(".json") else b"wheel fixture") for n in wanted}
        for n in wanted:p["assets"][n]["sha256"]=hashlib.sha256(payload[n]).hexdigest()
        cache=self.root/"cache";cache.mkdir()
        for n in wanted:(cache/n).write_bytes(payload[n])
        with patch.object(release,"metadata") as lookup, patch.object(release.subprocess,"run") as download, patch.object(release,"wheel_contract"):
            self.assertEqual(release.acquire_cached_wheel(p,cache,platform),cache/wheel)
            lookup.assert_not_called();download.assert_not_called()
        (cache/wheel).write_bytes(b"corrupt")
        def recover(args,**kwargs):
            self.assertEqual(args[-2:],["--pattern",wheel])
            dest=Path(args[args.index("--dir")+1])
            (dest/wheel).write_bytes(payload[wheel])
        with patch.object(release,"metadata",return_value=p), patch.object(release.subprocess,"run",side_effect=recover), patch.object(release,"wheel_contract"):
            self.assertEqual(release.acquire_cached_wheel(p,cache,platform),cache/wheel)
        self.assertEqual((cache/wheel).read_bytes(),payload[wheel])
        self.assertEqual(len(list(self.root.glob("rawmocs-wheel-quarantine-*/"+wheel))),1)
        (cache/wheel).unlink()
        def wrong(args,**kwargs):
            dest=Path(args[args.index("--dir")+1]);(dest/wheel).write_bytes(b"wrong")
        with patch.object(release,"metadata",return_value=p), patch.object(release.subprocess,"run",side_effect=wrong), patch.object(release,"wheel_contract"):
            with self.assertRaisesRegex(ValueError,"wheel download digest mismatch"):
                release.acquire_cached_wheel(p,cache,platform)
        self.assertFalse((cache/wheel).exists())

    def test_bad_release_assets_fail_before_mutation(self):
        before=self.snapshot()
        with patch.object(release,"metadata",return_value=self.future()),              patch.object(release,"verify_downloads",side_effect=ValueError("bad digest")):
            with self.assertRaisesRegex(ValueError,"bad digest"):
                release.refresh("latest")
        self.assertEqual(before,self.snapshot())

    def test_mirror_drift_rejected_before_lookup(self):
        p=self.root/"web/worker.js"
        p.write_text(p.read_text().replace("solver_version!=='"+self.old["version"]+"'",
                                           "solver_version!=='0.0.0'"))
        with patch.object(release,"metadata") as lookup:
            with self.assertRaisesRegex(ValueError,"generated version mismatch"):
                release.refresh("latest")
            lookup.assert_not_called()

    def test_future_sync_simulated_cargo_resolution(self):
        p=self.future();v=p["version"];old=self.old["version"];calls=[]
        def cargo(args,**kwargs):
            self.assertEqual(kwargs["cwd"],self.root)
            calls.append(args)
            if "--output" in args:
                self.assertEqual(Path(args[1]),self.root/"scripts/stage_rust_crate_candidate.py")
                staged=Path(args[args.index("--output")+1])
                self.assertFalse(staged.is_relative_to(self.root))
                staged.mkdir()
                shutil.copy2(self.root/"rust/quprs/Cargo.lock",staged/"Cargo.lock")
                return
            self.assertEqual(args[-4:],["-p","rawmocs","--precise",v])
            manifest=Path(args[args.index("--manifest-path")+1])
            # Cargo invoked on the member would update rust/Cargo.lock, NOT
            # rust/quprs/Cargo.lock. Require the staged isolated manifest.
            self.assertNotEqual(manifest,Path("rust/quprs/Cargo.toml"))
            lock=self.root/manifest.with_name("Cargo.lock")
            s=lock.read_text()
            pattern=r'(\[\[package\]\]\nname = "rawmocs"\nversion = ")'+re.escape(old)+r'("\nsource = "registry\+https://github\.com/rust-lang/crates\.io-index"\nchecksum = ")[0-9a-f]{64}(")'
            s,n=re.subn(pattern,lambda m:m[1]+v+m[2]+p["assets"][f"rawmocs-{v}.crate"]["sha256"]+m[3],s)
            self.assertEqual(n,1);lock.write_text(s)
        with patch.object(release,"metadata",return_value=p),              patch.object(release,"verify_downloads") as fetch,              patch.object(release.subprocess,"run",side_effect=cargo):
            plan=release.plan_refresh(v)
            release.apply_refresh(plan,self.root/"verified-assets")
            fetch.assert_called_once_with(p,self.root/"verified-assets")
        self.assertEqual(len(calls),3)
        self.assertIn('--output',calls[1])
        self.assertEqual(release.load(),p)
        release.check(p)
        print("RAWMOCS_SIMULATED_FUTURE_SYNC_PASS",v)

if __name__=="__main__":unittest.main()
