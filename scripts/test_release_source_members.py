import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from release_collect import file_sha, sha, source_member_facts


def pack(path, files):
    with tarfile.open(path, 'w:gz') as t:
        for n, data in files.items():
            info = tarfile.TarInfo(n)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


def j(value):
    return json.dumps(value, sort_keys=True).encode()


class SourceMemberTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sdist = self.root / 'quprs-1.0.tar.gz'
        self.source = self.root / 'quprs-native-rust-source-candidate.tar.gz'
        h = sha(b'crate')
        lock = f'[[package]]\nname="rawmocs"\nversion="0.5.1"\nsource="registry+https://github.com/rust-lang/crates.io-index"\nchecksum="{h}"\n'.encode()
        self.original = {'quprs-1.0/rust/Cargo.lock': lock, 'quprs-1.0/src/a.py': b'code'}
        pack(self.sdist, self.original)
        self.vendor = 'native-source/vendor/rawmocs-0.5.1/'
        self.receipt = dict(sdist=dict(name=self.sdist.name, sha256=file_sha(self.sdist)),
                            lock_sha256=sha(lock), registry_count=1, rawmocs_version='0.5.1')
        self.members = {'native-source/'+n: b for n,b in self.original.items()}
        self.members.update({'native-source/'+self.sdist.name: self.sdist.read_bytes(),
                             'native-source/rawmocs-release.json': j(dict(version='0.5.1', assets={'rawmocs-0.5.1.crate': {'sha256': h}})),
                             self.vendor+'LICENSE': b'license', self.vendor+'src/lib.rs': b'code',
                             self.vendor+'.cargo-checksum.json': j(dict(package=h, files={'LICENSE': sha(b'license'), 'src/lib.rs': sha(b'code')}))})
        self.notice_name = 'third-party/registry/rawmocs-0.5.1/LICENSE'

    def check(self):
        self.receipt.pop('archive', None)
        self.members['native-source/source-candidate.json'] = j(self.receipt)
        pack(self.source, self.members)
        self.receipt['archive'] = dict(name=self.source.name, sha256=file_sha(self.source))
        with self.sdist.open('rb') as a, self.source.open('rb') as b:
            return source_member_facts(a, b, self.receipt, self.receipt['sdist'])

    def test_valid_members(self):
        self.assertEqual(self.check(), {self.notice_name:sha(b'license')})

    def test_expanded_source_mismatch(self):
        self.members['native-source/quprs-1.0/src/a.py'] = b'changed'
        with self.assertRaisesRegex(ValueError, 'expanded source differs'): self.check()

    def test_vendor_file_mismatch(self):
        self.members[self.vendor+'src/lib.rs'] = b'changed'
        with self.assertRaisesRegex(ValueError, 'vendor checksum mismatch'): self.check()

    def test_missing_checksum(self):
        self.members.pop(self.vendor+'.cargo-checksum.json')
        with self.assertRaisesRegex(ValueError, 'missing vendor checksum'): self.check()

    def test_extra_vendor(self):
        self.members['native-source/vendor/extra/file'] = b'x'
        with self.assertRaisesRegex(ValueError, 'vendor package inventory'): self.check()

    def test_wrong_root(self):
        self.members['foreign/file'] = b'x'
        with self.assertRaisesRegex(ValueError, 'source root'): self.check()

    def test_wrong_rawmocs_pin(self):
        self.members['native-source/rawmocs-release.json'] = j(dict(version='0.5.1', assets={'rawmocs-0.5.1.crate': {'sha256': sha(b'other')}}))
        with self.assertRaisesRegex(ValueError, 'RaWMoCS source pin'): self.check()


if __name__ == '__main__': unittest.main()
