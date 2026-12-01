"""Offline archive integrity and safe extraction contracts."""
import hashlib
from pathlib import Path
import stat
import tempfile
import unittest
import warnings
import zipfile

from scripts.restore_codspeed_attempt_evidence import extract_verified


class RestoreAttemptEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "artifact.zip"
        self.destination = self.root / "isolated"

    def fixture(self, members):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.archive, "w") as archive:
                for name, payload in members:
                    archive.writestr(name, payload)
        return "sha256:" + hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_verified_zip(self):
        digest = self.fixture([("manifest.json", b"fixture"), ("nested/export.json", b"measure")])
        extract_verified(self.archive, self.destination, digest)
        self.assertEqual((self.destination / "nested/export.json").read_bytes(), b"measure")

    def test_digest_mismatch(self):
        self.fixture([("manifest.json", b"fixture")])
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            extract_verified(self.archive, self.destination, "sha256:" + "0" * 64)
        self.assertFalse(self.destination.exists())

    def test_traversal(self):
        digest = self.fixture([("../escape", b"bad")])
        with self.assertRaisesRegex(ValueError, "unsafe"):
            extract_verified(self.archive, self.destination, digest)
        self.assertFalse((self.root / "escape").exists())

    def test_duplicate(self):
        digest = self.fixture([("manifest.json", b"a"), ("manifest.json", b"b")])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            extract_verified(self.archive, self.destination, digest)

    def test_symlink(self):
        link = zipfile.ZipInfo("escape")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        digest = self.fixture([(link, b"../escape")])
        with self.assertRaisesRegex(ValueError, "unsafe"):
            extract_verified(self.archive, self.destination, digest)

    def test_existing_destination_rejected(self):
        digest = self.fixture([("manifest.json", b"fixture")])
        self.destination.mkdir()
        with self.assertRaises(FileExistsError):
            extract_verified(self.archive, self.destination, digest)
