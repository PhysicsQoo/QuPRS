import json
import tempfile
import unittest
from pathlib import Path
from reconcile_crate import reconcile
import hashlib


class CrateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'quprs-0.18.2.crate'; self.data = b'approved archive'
        self.path.write_bytes(self.data); self.sha = hashlib.sha256(self.data).hexdigest()
        self.row = dict(crate='quprs', num='0.18.2', checksum=self.sha, yanked=False)
        self.calls = []
    def get(self, url, missing=False):
        self.calls.append((url, missing))
        return json.dumps({'version':self.row}).encode() if missing else self.data
    def check(self, get=None):
        return reconcile('0.18.2',self.path,self.sha,get or self.get)
    def test_present_exact(self):
        self.assertEqual(self.check(),'PRESENT_EXACT'); self.assertEqual(len(self.calls),2)
    def test_missing(self):
        self.assertEqual(self.check(lambda url,missing=False:None),'MISSING')
    def test_conflict_or_yanked(self):
        for key,value in [('checksum','0'*64),('yanked',True),('num','0.18.3'),('crate','other')]:
            previous=self.row[key];self.row[key]=value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'identity conflict'):self.check()
            self.row[key]=previous
    def test_different_registry_archive(self):
        def get(url,missing=False):return self.get(url,missing) if missing else b'different'
        with self.assertRaisesRegex(ValueError,'bytes conflict'):self.check(get)
    def test_local_tamper_before_network(self):
        self.path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'differs from approval'):self.check()
        self.assertEqual(self.calls,[])
    def test_unknown_is_not_missing(self):
        def get(*args,**kwargs):raise TimeoutError('network')
        with self.assertRaises(TimeoutError):self.check(get)
    def test_unknown_registry_schema(self):
        with self.assertRaises(KeyError):self.check(lambda *a,**k:b'{}')

if __name__ == '__main__': unittest.main()
