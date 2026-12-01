"""Network-free recovery contracts; fake responses are not upstream evidence."""
from hashlib import sha256
from io import BytesIO
from http.client import IncompleteRead
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError

from scripts.fetch_codspeed_runner import acquire, InfrastructureFailure, IntegrityFailure

NAME = "codspeed-runner-installer.sh"
BYTES = b"immutable fixture"
PIN = {"schema":"quprs-codspeed-runner-pin-v1", "version":"5.8.0",
       "repository":"CodSpeedHQ/codspeed", "assets":{NAME:{
           "size":len(BYTES),"sha256":sha256(BYTES).hexdigest()}}}


class Fake:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.requests = []
    def open(self, request, timeout):
        self.requests.append(request.full_url)
        answer = next(self.answers)
        if isinstance(answer, int):
            raise HTTPError("https://example.invalid/signed-secret", answer, "fixture", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return BytesIO(answer)


class DownloadContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name) / "cache"
        self.cache.mkdir()
    def run_fetch(self, fake):
        return acquire(NAME, self.cache, pin=PIN, opener=fake, sleep=lambda _:None, nonce=lambda:7)
    def test_refresh_618(self):
        fake = Fake([618, BYTES])
        self.assertEqual(self.run_fetch(fake).read_bytes(), BYTES)
        self.assertEqual(len(set(fake.requests)), 2)
        self.assertTrue(all(u.startswith("https://github.com/CodSpeedHQ/codspeed/releases/download/v5.8.0/") for u in fake.requests))
    def test_exhaustion(self):
        fake = Fake([618,618,618])
        with self.assertRaisesRegex(InfrastructureFailure, "exhausted 3"):
            self.run_fetch(fake)
        self.assertEqual(len(fake.requests),3)
        self.assertEqual(list(self.cache.rglob(NAME)),[])
    def test_network_recovery(self):
        fake=Fake([URLError("test"),503,BYTES])
        self.assertEqual(self.run_fetch(fake).read_bytes(),BYTES)
    def test_truncated_transport_recovery(self):
        fake=Fake([IncompleteRead(b'partial'),BYTES])
        self.assertEqual(self.run_fetch(fake).read_bytes(),BYTES)
    def test_permanent_status(self):
        fake=Fake([404,BYTES])
        with self.assertRaisesRegex(InfrastructureFailure,"404"):
            self.run_fetch(fake)
        self.assertEqual(len(fake.requests),1)
    def test_bad_hash_no_retry(self):
        fake=Fake([b"x"*len(BYTES),BYTES])
        with self.assertRaises(IntegrityFailure):
            self.run_fetch(fake)
        self.assertEqual(len(fake.requests),1)
        self.assertEqual(list(self.cache.rglob(NAME)),[])
    def test_cached_bytes_verified(self):
        fake=Fake([BYTES])
        target=self.run_fetch(fake)
        self.assertEqual(self.run_fetch(fake),target)
        self.assertEqual(len(fake.requests),1)
        target.write_bytes(b"x"*len(BYTES))
        recovery = Fake([BYTES])
        self.assertEqual(self.run_fetch(recovery), target)
        self.assertEqual(target.read_bytes(), BYTES)
        self.assertEqual(len(recovery.requests), 1)

    def test_corrupt_cache_and_changed_upstream_fail_closed(self):
        target = self.run_fetch(Fake([BYTES]))
        target.write_bytes(b"x"*len(BYTES))
        fake = Fake([b"y"*len(BYTES), BYTES])
        with self.assertRaisesRegex(IntegrityFailure, "downloaded asset digest/size mismatch"):
            self.run_fetch(fake)
        self.assertFalse(target.exists())
        self.assertEqual(len(fake.requests), 1)

    def test_new_pin_does_not_reuse_old_bytes(self):
        target = self.run_fetch(Fake([BYTES]))
        updated = b"official updated fixture"
        pin = {**PIN, "version": "5.8.1",
               "assets": {NAME: {"size": len(updated), "sha256": sha256(updated).hexdigest()}}}
        fake = Fake([updated])
        new_target = acquire(NAME, self.cache, pin=pin, opener=fake)
        self.assertNotEqual(new_target, target)
        self.assertEqual(target.read_bytes(), BYTES)
        self.assertEqual(new_target.read_bytes(), updated)
        self.assertEqual(len(fake.requests), 1)
    def test_instrument_refresh_618(self):
        name = "valgrind_3.26.0-0codspeed14_ubuntu-24.04_amd64.deb"
        pin = {"schema": "quprs-codspeed-valgrind-pin-v1",
               "repository": "CodSpeedHQ/valgrind-codspeed",
               "version": "3.26.0-0codspeed14",
               "assets": {name: {"size": len(BYTES), "sha256": sha256(BYTES).hexdigest()}}}
        fake = Fake([618, BYTES])
        result = acquire(name, self.cache, pin=pin, opener=fake, sleep=lambda _:None, nonce=lambda:7)
        self.assertEqual(result.read_bytes(), BYTES)
        self.assertEqual(len(set(fake.requests)), 2)
        self.assertTrue(all(u.startswith("https://github.com/CodSpeedHQ/valgrind-codspeed/releases/download/3.26.0-0codspeed14/") for u in fake.requests))

    def test_unknown_asset(self):
        fake=Fake([])
        with self.assertRaises(IntegrityFailure):
            acquire("../bad", self.cache, pin=PIN, opener=fake)
        self.assertEqual(fake.requests,[])

if __name__ == "__main__":
    unittest.main()
