#!/usr/bin/env python3
"""Promote two exact native Buildx digests, never mutable architecture tags."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ARCHES = ('amd64', 'arm64')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def digest(value):
    return isinstance(value, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', value) is not None


def check_receipt(row, repository, revision, run_id, attempt, arch, registries):
    require(set(row) == {'schema', 'repository', 'revision', 'run_id', 'attempt', 'arch', 'registries', 'digest'}
            and type(row['schema']) is int and row['schema'] == 1, 'Docker receipt schema')
    require(row['repository'] == repository and row['revision'] == revision
            and type(row['run_id']) is int and row['run_id'] == run_id
            and type(row['attempt']) is int and row['attempt'] == attempt
            and row['arch'] == arch and row['registries'] == registries
            and digest(row['digest']), 'Docker receipt identity')
    return row['digest']


def index_members(data, arch=None, expected_digest=None):
    if expected_digest is not None:
        actual = 'sha256:' + hashlib.sha256(data).hexdigest()
        if actual != expected_digest and data.endswith(b'\n'):
            data = data[:-1]
            actual = 'sha256:' + hashlib.sha256(data).hexdigest()
        require(actual == expected_digest, 'registry source digest mismatch')
    row = json.loads(data)
    require(row.get('schemaVersion') == 2 and isinstance(row.get('manifests'), list), 'expected OCI index or manifest list')
    descriptors = row['manifests']
    require(descriptors and all(digest(d.get('digest')) and type(d.get('size')) is int and d['size'] > 0
                                and d.get('mediaType') and isinstance(d.get('platform'), dict) for d in descriptors), 'invalid manifest descriptor')
    require(len({d['digest'] for d in descriptors}) == len(descriptors), 'duplicate manifest descriptor')
    images = [d for d in descriptors if d['platform'].get('os') == 'linux' and d['platform'].get('architecture') in ARCHES]
    wanted = [arch] if arch else list(ARCHES)
    require(sorted(d['platform']['architecture'] for d in images) == sorted(wanted), 'wrong platform inventory')
    image_ids = {d['digest'] for d in images}
    for d in descriptors:
        if d in images:
            continue
        annotations = d.get('annotations', {})
        require(d['platform'].get('os') == d['platform'].get('architecture') == 'unknown'
                and annotations.get('vnd.docker.reference.type') == 'attestation-manifest'
                and annotations.get('vnd.docker.reference.digest') in image_ids, 'unexpected index member')
    return {d['digest']: d for d in descriptors}


def inspect(ref, missing=False):
    r = subprocess.run(['docker', 'buildx', 'imagetools', 'inspect', '--raw', ref], capture_output=True, timeout=90)
    if r.returncode:
        detail = r.stderr.decode(errors='replace').strip().lower()
        if missing and re.search(r'(?:manifest unknown|manifest_unknown|: not found)\s*$', detail):
            return None
        raise ValueError('registry manifest readback failed: ' + ref)
    return r.stdout


def create(ref, sources):
    subprocess.run(['docker', 'buildx', 'imagetools', 'create', '-t', ref, *sources], check=True, timeout=180)


def promote(ref, expected, sources, read=inspect, write=create, previous=None):
    """Read existing bytes first. A mutation is attempted at most once."""
    observed = read(ref, missing=True)
    if observed is not None:
        members = index_members(observed)
        if members == expected:
            return 'PRESENT_EXACT'
        require(previous is not None and members in previous, 'immutable registry target conflict: ' + ref)
    try:
        write(ref, sources)
    except (subprocess.SubprocessError, OSError):
        # The remote may have committed before the client failed. Never repeat POST.
        pass
    observed = read(ref, missing=True)
    require(observed is not None and index_members(observed) == expected, 'registry promotion not confirmed: ' + ref)
    return 'PROMOTED_EXACT'


def acquire(api, folder, repository, revision, run_id, attempt, registries):
    from release_acquire import attempt_jobs, select_jobs, timestamp, upload_receipt
    from release_candidate_policy import artifact_pages
    from release_collect import open_zip
    from release_evidence import load
    root = f'repos/{repository}/actions/runs/{run_id}'
    run = api.json(root)
    require(run['id'] == run_id and run['run_attempt'] == attempt and run['head_sha'] == revision
            and run['path'] == '.github/workflows/docker-build.yml' and run['event'] in ('push','workflow_dispatch')
            and run['status'] in ('in_progress','queued') and run['repository']['full_name'] == repository
            and run['head_repository']['full_name'] == repository, 'Docker producer run identity')
    names = [f'Docker image build ({arch})' for arch in ARCHES]
    jobs = select_jobs(dict(run_attempt=attempt, run_id=run_id, head_sha=revision, required_jobs=names),
                       [attempt_jobs(api, f'{root}/attempts/{n}') for n in range(1, attempt+1)])
    rows = artifact_pages(api, root)
    result = {}
    for arch, job_name in zip(ARCHES, names):
        job = jobs[job_name]
        original = job['run_attempt']
        name = f'quprs-docker-digest-{arch}-attempt-{original}'
        matches = [a for a in rows if a['name'] == name and timestamp(job['started_at']) <= timestamp(a['created_at']) <= timestamp(job['completed_at'])]
        require(len(matches) == 1, 'missing or ambiguous Docker receipt')
        a = matches[0]; link = a['workflow_run']
        require(type(a['id']) is int and a['id'] > 0 and a['expired'] is False and digest(a['digest'])
                and link['id'] == run_id and link['head_sha'] == revision
                and link['repository_id'] == link['head_repository_id'] == run['repository']['id'], 'Docker artifact identity')
        steps = [s for s in job['steps'] if s['name'] == 'Retain exact pushed image digest']
        require(len(steps) == 1 and steps[0]['status'] == 'completed' and steps[0]['conclusion'] == 'success', 'Docker upload step')
        upload_receipt(api.get(f'repos/{repository}/actions/jobs/{job["id"]}/logs'),
                       dict(id=a['id'], name=name, zip_sha256=a['digest'][7:]))
        path = folder / f'{a["id"]}.zip'
        api.get(f'repos/{repository}/actions/artifacts/{a["id"]}/zip', path)
        with path.open('rb') as f:
            require('sha256:' + hashlib.file_digest(f, 'sha256').hexdigest() == a['digest'], 'Docker receipt ZIP digest')
            f.seek(0)
            with open_zip(f) as z:
                require(z.namelist() == ['digest-receipt.json'] and z.getinfo('digest-receipt.json').file_size < 16384
                        and z.testzip() is None, 'Docker receipt ZIP inventory')
                row = load(z.read('digest-receipt.json'))
        result[arch] = check_receipt(row, repository, revision, run_id, original, arch, registries)
    require(api.json(root)['run_attempt'] == attempt, 'Docker run attempt changed')
    return result


def stable_version(tag):
    match = re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)', tag)
    return tuple(map(int, match.groups())) if match else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('record','promote'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    repository, revision = os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_SHA']
    run_id, attempt = int(os.environ['GITHUB_RUN_ID']), int(os.environ['GITHUB_RUN_ATTEMPT'])
    registries = [os.environ['GHCR_REPO'], os.environ['DH_REPO']]
    require(len(set(registries)) == 2 and all(re.fullmatch(r'[a-z0-9][a-z0-9._/-]+', n) for n in registries), 'registry repository names')
    if args.command == 'record':
        arch = os.environ['ARCH']; h = os.environ['BUILD_DIGEST']
        require(arch in ARCHES and digest(h), 'invalid build digest')
        row = dict(schema=1, repository=repository, revision=revision, run_id=run_id,
                   attempt=attempt, arch=arch, registries=registries, digest=h)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('xb') as f:
            f.write(canonical(row))
        return
    from release_acquire import GitHubReadOnly
    api = GitHubReadOnly()
    tag = os.environ['GITHUB_REF'].removeprefix('refs/tags/')
    version = stable_version(tag)
    is_tag = os.environ['GITHUB_REF'].startswith('refs/tags/')
    if is_tag:
        # Version tags must be the immutable signed tag at the checkout.
        require(re.fullmatch(r'v\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?', tag), 'Docker promotion requires version tag')
        ref = api.json(f'repos/{repository}/git/ref/tags/{tag}')['object']
        require(ref['type'] == 'tag', 'unsigned lightweight tag')
        obj = api.json(f'repos/{repository}/git/tags/{ref["sha"]}')
        require(obj['verification']['verified'] is True and obj['object']['sha'] == revision, 'unverified Docker release tag')
        subprocess.run(['git','merge-base','--is-ancestor',revision,'refs/remotes/origin/main'], check=True)
        tags = subprocess.check_output(['git','tag','--list','v*'],text=True).splitlines()
        versions = sorted((stable_version(t),t) for t in tags if stable_version(t) is not None)
        require(tag in tags, 'release tag absent from source checkout')
    else:
        require(os.environ['GITHUB_EVENT_NAME'] == 'workflow_dispatch', 'unexpected Docker publication event')
        version = None; versions = []
    with tempfile.TemporaryDirectory(prefix='docker-digest-') as directory:
        digests = acquire(api, Path(directory), repository, revision, run_id, attempt, registries)
    # Read both registries before any writes. Attestation descriptors are retained.
    plans = []
    for repo in registries:
        sources = [repo+'@'+digests[a] for a in ARCHES]
        expected = {}
        for arch, src in zip(ARCHES, sources):
            members = index_members(inspect(src), arch, digests[arch])
            require(not set(members) & set(expected), 'overlapping architecture descriptors')
            expected.update(members)
        plans.append((repo,sources,expected))
    for repo,sources,expected in plans:
        # Full source SHA avoids ambiguity between unrelated short-SHA names.
        refs = [repo+':sha-'+revision, repo+':sha-'+revision[:7]]
        if is_tag:
            refs.append(repo+':'+tag[1:])
        for ref in refs:
            print(ref, promote(ref,expected,sources), flush=True)
    if version is not None and versions[-1][0] == version:
        for repo,sources,expected in plans:
            # Never move latest backwards or overwrite an unclassified latest.
            previous = []
            current = inspect(repo+':latest', missing=True)
            if current is not None and index_members(current) != expected:
                for _, old in reversed(versions[:-1]):
                    data = inspect(repo+':'+old[1:], missing=True)
                    if data is not None and index_members(data) == index_members(current):
                        previous.append(index_members(data)); break
                require(previous, 'cannot establish monotonic latest predecessor')
            print(repo+':latest', promote(repo+':latest',expected,sources,previous=previous), flush=True)
    print('DOCKER_DIGEST_PROMOTION_VERIFIED', json.dumps(digests, sort_keys=True))


if __name__ == '__main__':
    main()
