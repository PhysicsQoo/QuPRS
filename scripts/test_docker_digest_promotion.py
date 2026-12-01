import hashlib
import json
import subprocess
import unittest
from docker_digest_promotion import check_receipt, index_members, promote, stable_version


def descriptor(arch, code):
    return dict(digest='sha256:'+code*64,size=101,mediaType='application/vnd.oci.image.manifest.v1+json',
                platform=dict(os='linux',architecture=arch))


def index(*rows):
    return json.dumps(dict(schemaVersion=2,manifests=list(rows))).encode()


class DockerPromotionTests(unittest.TestCase):
    def setUp(self):
        self.x=descriptor('amd64','a');self.y=descriptor('arm64','b')
        self.data=index(self.x,self.y);self.expected=index_members(self.data)
        self.remote={};self.writes=[]
    def read(self, ref, missing=False):return self.remote.get(ref)
    def write(self, ref, sources):self.writes.append((ref,sources));self.remote[ref]=self.data
    def test_exact_digest_and_attestation(self):
        a=dict(descriptor('unknown','c'),platform=dict(os='unknown',architecture='unknown'),annotations={'vnd.docker.reference.type':'attestation-manifest','vnd.docker.reference.digest':self.x['digest']})
        raw=index(self.x,a);h='sha256:'+hashlib.sha256(raw).hexdigest()
        self.assertEqual(len(index_members(raw+b'\n','amd64',h)),2)
        with self.assertRaisesRegex(ValueError,'source digest'):index_members(raw,'amd64','sha256:'+'0'*64)
        a['annotations']['vnd.docker.reference.digest']=self.y['digest']
        with self.assertRaisesRegex(ValueError,'unexpected'):index_members(index(self.x,a),'amd64')
    def test_wrong_platform(self):
        with self.assertRaises(ValueError):index_members(index(self.y),'amd64')
        with self.assertRaises(ValueError):index_members(index(self.x,self.x))
    def test_exact_recovery_no_write(self):
        self.remote['tag']=self.data
        self.assertEqual(promote('tag',self.expected,['one','two'],self.read,self.write),'PRESENT_EXACT');self.assertFalse(self.writes)
    def test_conflict_no_overwrite(self):
        self.remote['tag']=index(descriptor('amd64','c'),self.y)
        with self.assertRaisesRegex(ValueError,'conflict'):promote('tag',self.expected,['one','two'],self.read,self.write)
        self.assertFalse(self.writes)
    def test_committed_timeout(self):
        def write(ref,sources):self.write(ref,sources);raise subprocess.TimeoutExpired('docker',1)
        self.assertEqual(promote('tag',self.expected,['one','two'],self.read,write),'PROMOTED_EXACT');self.assertEqual(len(self.writes),1)
    def test_unknown_timeout_no_retry(self):
        def write(ref,sources):self.writes.append(ref);raise subprocess.TimeoutExpired('docker',1)
        with self.assertRaisesRegex(ValueError,'not confirmed'):promote('tag',self.expected,['one','two'],self.read,write)
        self.assertEqual(len(self.writes),1)
    def test_latest_only_classified_predecessor(self):
        old=index(descriptor('amd64','c'),self.y);self.remote['latest']=old
        self.assertEqual(promote('latest',self.expected,['one','two'],self.read,self.write,previous=[index_members(old)]),'PROMOTED_EXACT')
    def test_receipt_identity(self):
        r=dict(schema=1,repository='owner/repo',revision='a'*40,run_id=1,attempt=2,arch='amd64',registries=['one','two'],digest=self.x['digest'])
        self.assertEqual(check_receipt(r,'owner/repo','a'*40,1,2,'amd64',['one','two']),self.x['digest'])
        with self.assertRaises(ValueError):check_receipt(r,'owner/repo','a'*40,1,1,'amd64',['one','two'])
    def test_versions(self):
        self.assertEqual(stable_version('v0.18.2'),(0,18,2));self.assertIsNone(stable_version('v0.18.2-rc.1'))

if __name__=='__main__':unittest.main()
