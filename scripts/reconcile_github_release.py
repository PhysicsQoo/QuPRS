"""Resume a release by immutable asset bytes; never overwrite or delete assets."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(directory):
    require(directory.is_dir() and not directory.is_symlink(), 'release asset directory')
    result = {}
    for p in sorted(directory.iterdir()):
        require(p.is_file() and not p.is_symlink() and re.fullmatch(r'[A-Za-z0-9_.-]+', p.name)
                and p.stat().st_size > 0, 'invalid local asset')
        result[p.name] = (p.stat().st_size, file_hash(p))
    require(result and 'SHA256SUMS.txt' in result, 'missing local inventory')
    sums = (directory / 'SHA256SUMS.txt').read_text().splitlines()
    require(len(sums) == len(result) - 1, 'checksum inventory')
    require(sorted(sums) == sorted(h + '  ' + n for n, (_, h) in result.items() if n != 'SHA256SUMS.txt'), 'local checksum mismatch')
    return result


def reconcile(api, tag, directory, notes):
    require(re.fullmatch(r'v\d+\.\d+\.\d+', tag), 'stable release tag required')
    expected = inventory(directory)
    release = api.find(tag)
    if release is None:
        # An ambiguous create response is reconciled, not repeated.
        try:
            api.create(tag, notes)
        except (subprocess.SubprocessError, OSError):
            pass
        release = api.find(tag)
        require(release is not None and release['draft'] is True, 'draft creation not confirmed')
    rid = release['id']
    verified = {}

    def check():
        row = api.find(tag)
        require(row is not None and row['id'] == rid and row['tag_name'] == tag
                and row['prerelease'] is False, 'release identity changed')
        seen = set()
        for asset in api.assets(rid):
            name = asset['name']
            require(name in expected and name not in seen and asset['state'] == 'uploaded', 'unexpected release asset: ' + name)
            size, h = expected[name]
            require(asset['size'] == size and asset.get('digest') in (None, 'sha256:' + h), 'release asset metadata conflict: ' + name)
            # Hash each immutable asset ID once; do not download every large
            # archive again after each missing file. Metadata must remain stable.
            key = (asset['id'], name, size, h)
            if key not in verified:
                require(api.asset_hash(asset['id']) == (size, h), 'release asset bytes conflict: ' + name)
                verified[key] = True
            seen.add(name)
        return row, set(expected) - seen

    row, missing = check()
    attempted = set()
    while missing:
        name = min(missing)
        require(name not in attempted, 'asset disappeared after upload: ' + name)
        attempted.add(name)
        require(inventory(directory) == expected, 'local assets changed before upload')
        try:
            api.upload(tag, directory / name)
        except (subprocess.SubprocessError, OSError):
            pass
        row, missing = check()
        require(name not in missing, 'asset upload not confirmed: ' + name)
    row, missing = check()
    require(not missing, 'release inventory incomplete')
    if row['draft']:
        try:
            api.publish(tag)
        except (subprocess.SubprocessError, OSError):
            pass
    row, missing = check()
    require(row['draft'] is False and not missing, 'public release not confirmed')
    return {'status': 'GITHUB_RELEASE_EXACT', 'release_id': rid, 'assets': len(expected)}


class GitHub:
    def __init__(self, repo):
        self.repo = repo

    def get(self, endpoint):
        pages = json.loads(subprocess.check_output(['gh', 'api', '--paginate', '--slurp',
            f'repos/{self.repo}/{endpoint}'], timeout=90))
        return [row for page in pages for row in page]

    def find(self, tag):
        rows = [r for r in self.get('releases?per_page=100') if r['tag_name'] == tag]
        require(len(rows) <= 1, 'ambiguous release tag')
        return rows[0] if rows else None

    def assets(self, rid):
        return self.get(f'releases/{rid}/assets?per_page=100')

    def asset_hash(self, aid):
        with tempfile.TemporaryFile() as stream:
            subprocess.run(['gh', 'api', '-H', 'Accept: application/octet-stream',
                            f'repos/{self.repo}/releases/assets/{aid}'], stdout=stream, check=True, timeout=180)
            size = stream.tell(); stream.seek(0)
            return size, hashlib.file_digest(stream, 'sha256').hexdigest()

    def create(self, tag, notes):
        subprocess.run(['gh','release','create',tag,'--repo',self.repo,'--verify-tag','--draft',
                        '--title','Release '+tag,'--notes-file',str(notes)],check=True,timeout=90)

    def upload(self, tag, path):
        subprocess.run(['gh','release','upload',tag,str(path),'--repo',self.repo],check=True,timeout=180)

    def publish(self, tag):
        # Let GitHub choose latest automatically, rather than forcing an old tag latest.
        subprocess.run(['gh','release','edit',tag,'--repo',self.repo,'--draft=false'],check=True,timeout=90)


def main():
    import os
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, required=True)
    p.add_argument('--notes', type=Path, required=True)
    a = p.parse_args()
    repo, tag = os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_REF_NAME']
    require(repo == 'PhysicsQoo/QuPRS' and os.environ['GITHUB_REF'] == 'refs/tags/' + tag, 'trusted tag context')
    print(json.dumps(reconcile(GitHub(repo), tag, a.directory, a.notes), sort_keys=True))


if __name__ == '__main__':
    main()
