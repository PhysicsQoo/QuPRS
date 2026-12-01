import tempfile
import unittest
from pathlib import Path

from release_evidence import canonical, load
from release_package_receipt import before, build, finish, number, verify


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "dist"
        self.folder.mkdir()
        self.wheel = self.folder / "quprs-1.0.0-cp311-abi3-manylinux.whl"
        self.wheel.write_bytes(b"original wheel")
        self.ctx = dict(repository="PhysicsQoo/QuPRS", run_id=123, run_attempt=1, revision="a"*40, tree="b"*40)
        self.start = self.root / "before.json"
        self.end = self.root / "smoke.json"

    def setup_build(self):
        return build(self.folder, "wheel", "ubuntu-latest", self.ctx)

    def args(self, ctx=None, aid=78):
        return self.folder, "wheel", "ubuntu-latest", "3.12", aid, ctx or self.ctx

    def test_carried_producer(self):
        self.setup_build(); ctx = dict(self.ctx, run_attempt=2)
        before(*self.args(ctx), self.start)
        receipt = finish(*self.args(ctx), self.start, self.end)
        self.assertEqual(receipt["producer"]["run_attempt"], 1)
        self.assertEqual(receipt["consumer"]["run_attempt"], 2)
        self.assertEqual(receipt["status"], "INSTALLED_SMOKE_PASS")
        self.assertEqual(receipt, load(self.end.read_bytes()))

    def test_checkout_and_run_drift(self):
        self.setup_build()
        for key, value in (("tree", "c"*40), ("revision", "c"*40), ("run_id", 124), ("repository", "fork/repo")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                before(*self.args(dict(self.ctx, **{key: value})), self.start)
        self.assertFalse(self.start.exists())

    def test_tampered_package_after_install(self):
        self.setup_build(); before(*self.args(), self.start)
        self.wheel.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "package bytes mismatch"):
            finish(*self.args(), self.start, self.end)
        self.assertFalse(self.end.exists())

    def test_different_artifact_id_or_python(self):
        self.setup_build(); before(*self.args(), self.start)
        with self.assertRaisesRegex(ValueError, "install input changed"):
            finish(*self.args(aid=79), self.start, self.end)
        with self.assertRaises(ValueError):
            finish(self.folder, "wheel", "ubuntu-latest", "3.13", 78, self.ctx, self.start, self.end)

    def test_wrong_platform_and_future_producer(self):
        build(self.folder, "wheel", "ubuntu-latest", dict(self.ctx, run_attempt=2))
        with self.assertRaises(ValueError): before(*self.args(), self.start)
        with self.assertRaises(ValueError): verify(self.folder, "wheel", "macos-15", dict(self.ctx, run_attempt=2))

    def test_duplicate_package_and_overwrite(self):
        self.setup_build()
        with self.assertRaises(FileExistsError): self.setup_build()
        (self.folder / "extra.whl").write_bytes(b"extra")
        with self.assertRaises(ValueError): before(*self.args(), self.start)

    def test_tampered_receipt(self):
        self.setup_build(); before(*self.args(), self.start)
        p = self.folder / "build-receipt.json"
        p.write_bytes(p.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "install input changed"):
            finish(*self.args(), self.start, self.end)

    def test_shared_sdist(self):
        self.wheel.unlink(); (self.folder / "quprs-1.0.0.tar.gz").write_bytes(b"sdist")
        build(self.folder, "sdist", "shared", self.ctx)
        args = self.folder, "sdist", "macos-15", "3.12", 78, self.ctx
        before(*args, self.start)
        self.assertEqual(finish(*args, self.start, self.end)["platform"], "macos-15")

    def test_invalid_id(self):
        for v in ("", "0", "-1", "1,2", "1\n2"):
            with self.assertRaises(ValueError): number(v)


if __name__ == "__main__": unittest.main()
