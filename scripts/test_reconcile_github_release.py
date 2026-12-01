import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from reconcile_github_release import reconcile


class API:
    def __init__(self):
        self.release = None; self.data = {}; self.writes = []; self.ambiguous = False
    def find(self, tag): return self.release
    def create(self, tag, notes):
        self.writes.append('create'); self.release = dict(id=1, tag_name=tag, draft=True, prerelease=False)
    def assets(self, rid):
        return [dict(id=n,name=n,state='uploaded',size=len(b),digest='sha256:'+hashlib.sha256(b).hexdigest()) for n,b in self.data.items()]
    def asset_hash(self, aid):
        b=self.data[aid]; return len(b),hashlib.sha256(b).hexdigest()
    def upload(self, tag, path):
        self.writes.append(path.name); self.data[path.name]=path.read_bytes()
        if self.ambiguous: raise subprocess.TimeoutExpired('gh',1)
    def publish(self, tag):
        self.writes.append('publish'); self.release['draft']=False


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        (self.root/'a.whl').write_bytes(b'one');(self.root/'b.crate').write_bytes(b'two')
        (self.root/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(b).hexdigest()+'  '+n+'\n' for n,b in [('a.whl',b'one'),('b.crate',b'two')]))
        self.api=API()
    def check(self):return reconcile(self.api,'v0.18.2',self.root,Path('notes'))
    def test_new_release(self):
        self.assertEqual(self.check()['assets'],3);self.assertFalse(self.api.release['draft']);self.assertEqual(self.api.writes[0],'create');self.assertEqual(self.api.writes[-1],'publish')
    def test_exact_recovery_no_write(self):
        self.check();self.api.writes.clear();self.check();self.assertEqual(self.api.writes,[])
    def test_partial_draft(self):
        self.api.create('v0.18.2',None);self.api.data['a.whl']=b'one';self.api.writes.clear();self.check();self.assertNotIn('a.whl',self.api.writes)
    def test_conflict(self):
        self.api.create('v0.18.2',None);self.api.data['a.whl']=b'bad';self.api.writes.clear()
        with self.assertRaisesRegex(ValueError,'metadata conflict'):self.check()
        self.assertEqual(self.api.writes,[])
    def test_ambiguous_upload(self):
        self.api.ambiguous=True;self.check();self.assertEqual(self.api.writes.count('a.whl'),1)
    def test_unknown_upload_no_retry(self):
        def fail(*args):self.api.writes.append('failed');raise subprocess.TimeoutExpired('gh',1)
        self.api.upload=fail
        with self.assertRaisesRegex(ValueError,'upload not confirmed'):self.check()
        self.assertEqual(self.api.writes.count('failed'),1);self.assertTrue(self.api.release['draft'])
    def test_extra_remote(self):
        self.api.create('v0.18.2',None);self.api.data['extra']=b'x';self.api.writes.clear()
        with self.assertRaisesRegex(ValueError,'unexpected release asset'):self.check()
        self.assertEqual(self.api.writes,[])
    def test_bytes_conflict_even_metadata_matches(self):
        self.check();self.api.writes.clear();self.api.asset_hash=lambda aid:(3,'0'*64)
        with self.assertRaisesRegex(ValueError,'bytes conflict'):self.check()
        self.assertEqual(self.api.writes,[])
    def test_local_tamper(self):
        (self.root/'a.whl').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'local checksum mismatch'):self.check()
        self.assertEqual(self.api.writes,[])

if __name__=='__main__':unittest.main()
