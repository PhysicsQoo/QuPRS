"""Offline archive and measurement argument integrity tests."""
import hashlib
import json
import os
from types import SimpleNamespace
from unittest.mock import patch
from io import BytesIO
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts import bootstrap_codspeed as b
from scripts.fetch_codspeed_runner import IntegrityFailure


class BootstrapContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def fixture(self, names):
        archive = self.root / "fixture.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name, kind in names:
                data = b"unchanged upstream bytes"
                member = tarfile.TarInfo(name)
                member.type = kind
                member.mode = 0o755
                if kind == tarfile.REGTYPE:
                    member.size = len(data)
                    tar.addfile(member, BytesIO(data))
                else:
                    member.linkname = "/etc/passwd"
                    tar.addfile(member)
        return archive, {"size": archive.stat().st_size,
                         "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}

    def test_extract_exact_regular_cli(self):
        path, pin = self.fixture([("codspeed-runner/codspeed", tarfile.REGTYPE)])
        result = b.extract_cli(path, self.root / "bin/codspeed", pin)
        self.assertEqual(result.read_bytes(), b"unchanged upstream bytes")

    def test_reject_traversal(self):
        path, pin = self.fixture([("../codspeed", tarfile.REGTYPE)])
        with self.assertRaises(IntegrityFailure):
            b.extract_cli(path, self.root / "bin/codspeed", pin)

    def test_reject_link(self):
        path, pin = self.fixture([("codspeed", tarfile.SYMTYPE)])
        with self.assertRaises(IntegrityFailure):
            b.extract_cli(path, self.root / "bin/codspeed", pin)

    def test_reject_ambiguous_executable(self):
        path, pin = self.fixture([("a/codspeed", tarfile.REGTYPE),
                                  ("b/codspeed", tarfile.REGTYPE)])
        with self.assertRaises(IntegrityFailure):
            b.extract_cli(path, self.root / "bin/codspeed", pin)

    def test_reject_bad_archive_digest(self):
        path, pin = self.fixture([("codspeed", tarfile.REGTYPE)])
        pin["sha256"] = "a" * 64
        with self.assertRaises(IntegrityFailure):
            b.extract_cli(path, self.root / "bin/codspeed", pin)

    def prepared(self):
        pin = json.loads(b.PIN_PATH.read_text())
        name = b.archive_name()
        package, instrument = b.instrument_asset(pin, os_info={"ID": "ubuntu", "VERSION_ID": "24.04"})
        self.instrument = instrument
        dest = self.root / "codspeed"
        dest.write_bytes(b"fixture executable")
        with patch.object(b.platform, "freedesktop_os_release", return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}):
            cohort = b.cache_cohort("simulation", pin, name)
        (self.root / "preflight.json").write_text(json.dumps({
            "schema": "quprs-codspeed-preflight-v1", "status": "PREFLIGHT_PASS",
            "mode": "simulation", "version": pin["version"], "archive": name,
            "archive_sha256": pin["assets"][name]["sha256"],
            "executable_sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
            "cohort": cohort,
            "instrument_package": package,
            "instrument_archive_sha256": instrument["assets"][package]["sha256"],
            "instrument_version": instrument["runtime_version"],
        }))
        return dest

    def measure(self, run, output):
        with patch.object(b.subprocess, "run", side_effect=run), patch.object(b.subprocess, "check_output", return_value="valgrind-3.26.0.codspeed14\n"), patch.object(b.platform, "freedesktop_os_release", return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}), patch.dict(os.environ, {"GITHUB_OUTPUT":str(output)}):
            return b.run_measurement("simulation", self.root, self.root / "cache",
                                     "python -m pytest --codspeed", "", "true", "false", "true")

    def test_official_args_and_fresh_run_id(self):
        cli = self.prepared()
        output = self.root / "output"
        def run(args):
            self.assertEqual(args, [str(cli), "run", "--mode=simulation",
                f"--setup-cache-dir={self.root / 'cache'}", "--cycle-estimation=true",
                "--exclude-allocations=false", "--simulation-track-subprocess",
                "--", "python -m pytest --codspeed"])
            output.write_text("run-id=official-fixture\n")
            return SimpleNamespace(returncode=0)
        self.assertEqual(self.measure(run, output), 0)

    def test_stale_run_id_rejected(self):
        self.prepared()
        output = self.root / "output"
        output.write_text("run-id=stale\n")
        self.assertEqual(self.measure(lambda _: SimpleNamespace(returncode=0), output), 1)

    def test_measurement_failure_not_retried(self):
        self.prepared()
        calls = []
        def run(args):
            calls.append(args)
            return SimpleNamespace(returncode=3)
        self.assertEqual(self.measure(run, self.root / "output"), 3)
        self.assertEqual(len(calls), 1)

    def test_changed_binary_rejected(self):
        cli = self.prepared()
        cli.write_bytes(b"modified executable")
        with self.assertRaises(IntegrityFailure):
            self.measure(lambda _: self.fail("must not execute changed binary"), self.root / "output")

    def test_missing_preflight_rejected(self):
        with self.assertRaisesRegex(IntegrityFailure, "preflight receipt"):
            self.measure(lambda _: self.fail("must not run without preflight"), self.root / "output")

    def test_malformed_preflight_rejected(self):
        (self.root / "preflight.json").write_text("[]")
        with self.assertRaisesRegex(IntegrityFailure, "preflight receipt"):
            self.measure(lambda _: self.fail("must not run without preflight"), self.root / "output")

    def test_missing_binary_rejected(self):
        self.prepared().unlink()
        with self.assertRaisesRegex(IntegrityFailure, "executable missing"):
            self.measure(lambda _: self.fail("must not run without binary"), self.root / "output")

    def test_duplicate_run_ids_rejected(self):
        self.prepared()
        output = self.root / "output"
        def run(args):
            output.write_text("run-id=one\nrun-id=two\n")
            return SimpleNamespace(returncode=0)
        self.assertEqual(self.measure(run, output), 1)

    def test_missing_prefetch_falls_back_to_pinned_acquisition(self):
        pin = json.loads(b.PIN_PATH.read_text())
        name = b.archive_name()
        expected = self.root / "downloaded"
        with patch.object(b, "acquire", return_value=expected) as acquire:
            self.assertEqual(b.acquire_verified(name, self.root, pin, True), expected)
        acquire.assert_called_once_with(name, self.root, pin=pin)

    def test_valid_cached_bytes_never_download(self):
        data = b"verified fixture"
        name = "fixture"
        digest = hashlib.sha256(data).hexdigest()
        pin = {"version": "fixture", "assets": {name: {"sha256": digest, "size": len(data)}}}
        path = self.root / "fixture" / digest / name
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
        with patch.object(b, "acquire", side_effect=AssertionError("cache hit must not download")):
            self.assertEqual(b.acquire_verified(name, self.root, pin, True), path)
            self.assertEqual(b.acquire_verified(name, self.root, pin, False), path)

    def test_corrupt_cached_bytes_quarantined_before_recovery(self):
        name = "fixture"
        digest = hashlib.sha256(b"good").hexdigest()
        pin = {"version": "fixture", "assets": {name: {"sha256": digest, "size": 4}}}
        cache = self.root / "cache"
        path = cache / "fixture" / digest / name
        path.parent.mkdir(parents=True)
        path.write_bytes(b"evil")
        def recovered(name, root, pin):
            self.assertFalse(path.exists())
            quarantined = list(self.root.glob("quprs-tool-quarantine-*/fixture"))
            self.assertEqual(len(quarantined), 1)
            self.assertEqual(quarantined[0].read_bytes(), b"evil")
            path.write_bytes(b"good")
            return path
        with patch.object(b, "acquire", side_effect=recovered) as acquire:
            self.assertEqual(b.acquire_verified(name, cache, pin, True), path)
        acquire.assert_called_once_with(name, cache, pin=pin)
        self.assertEqual(path.read_bytes(), b"good")

    def test_cache_probe_checks_all_assets(self):
        pin = json.loads(b.PIN_PATH.read_text())
        with patch.object(b, "instrument_asset", return_value=("instrument", {})):
            with patch.object(b, "cached_archive", side_effect=[None, None]) as probe:
                self.assertEqual(b.cache_status("simulation", self.root, pin), "miss")
                self.assertEqual(probe.call_count, 2)
            with patch.object(b, "cached_archive", side_effect=[self.root, self.root]):
                self.assertEqual(b.cache_status("simulation", self.root, pin), "hit")
            with patch.object(b, "cached_archive", side_effect=[self.root, None]):
                self.assertEqual(b.cache_status("simulation", self.root, pin), "miss")

    def test_pinned_instrument_target(self):
        pin = json.loads(b.PIN_PATH.read_text())
        name, instrument = b.instrument_asset(pin, system="Linux", machine="x86_64",
                                              os_info={"ID": "ubuntu", "VERSION_ID": "24.04"})
        self.assertEqual(name, "valgrind_3.26.0-0codspeed14_ubuntu-24.04_amd64.deb")
        self.assertEqual(instrument["assets"][name]["sha256"],
                         "1e9ddd9f6e5b331e2b24754cdf164e8a6c63b5b61de4e8e169f204527391ee19")

    def test_wrong_instrument_version_rejected(self):
        pin = json.loads(b.PIN_PATH.read_text())
        with patch.object(b.subprocess, "check_output", return_value="valgrind-3.27.0.codspeed15"):
            with self.assertRaisesRegex(IntegrityFailure, "version mismatch"):
                b.require_instrument_version(pin["simulation_instrument"])

    def test_prefetch_all_supported_consumer_images(self):
        pin = json.loads(b.PIN_PATH.read_text())
        instrument = pin["simulation_instrument"]
        expected = sorted(name for name in instrument["assets"] if name.endswith("_amd64.deb"))
        with patch.object(b, "acquire", side_effect=lambda name, cache, pin: cache / name) as acquire:
            with patch.object(b.platform, "freedesktop_os_release", side_effect=AssertionError("producer OS must not determine bundle")):
                results = b.prefetch_simulation(self.root, pin, machine="x86_64")
        self.assertEqual([p.name for p in results], expected)
        self.assertEqual(len(expected), 3)
        self.assertEqual([c.args[0] for c in acquire.call_args_list], expected)
        for distro in ("22.04", "24.04", "26.04"):
            name, _ = b.instrument_asset(pin, system="Linux", machine="x86_64",
                                        os_info={"ID": "ubuntu", "VERSION_ID": distro})
            self.assertIn(name, expected)

    def test_prefetch_arm64_has_own_complete_bundle(self):
        pin = json.loads(b.PIN_PATH.read_text())
        with patch.object(b, "acquire", side_effect=lambda name, cache, pin: cache / name):
            results = b.prefetch_simulation(self.root, pin, machine="aarch64")
        self.assertEqual(len(results), 3)
        self.assertTrue(all(p.name.endswith("_arm64.deb") for p in results))
