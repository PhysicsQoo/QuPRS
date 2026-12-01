"""Offline archive and measurement argument integrity tests."""
import hashlib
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
