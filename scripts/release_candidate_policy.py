"""Read-only Release-Ready package acquisition policy.

A protected caller pins the run request. Artifact identities come from GitHub,
not candidate-provided lists. This is not a tree/closure or publication seal.
"""
from release_acquire import attempt_jobs, collect, positive, run_identity, select_jobs, timestamp, validate_policy
from release_evidence import canonical, digest, require, sha

REPOSITORY = "PhysicsQoo/QuPRS"
REPOSITORY_ID = 1000013052
WORKFLOW = ".github/workflows/release-ready-main.yml"
PLATFORMS = ("ubuntu-latest", "ubuntu-24.04-arm", "macos-15-intel", "macos-15")
PYTHONS = ("3.11", "3.12", "3.13", "3.14")
REF_JOB = "Installed artifacts / Verify version and release ref"
SDIST_JOB = "Installed artifacts / Build source distribution"


def wheel_prefix(os):
    return f"Installed artifacts / Platform wheels ({os}) / "


def required_inventory():
    jobs = ["Source correctness / Pytest push source admission", REF_JOB, SDIST_JOB,
            "Release builder/drift parity", "Release policy negative tests", "Release-Ready / Required"]
    jobs += [f"Installed artifacts / Sdist smoke ({os}, py3.12)" for os in ("ubuntu-latest", "macos-15")]
    artifacts = {
        "quprs-release-recipe": ("Release builder/drift parity", "Upload exact tracked recipe evidence"),
        "quprs-crate-admission": (REF_JOB, "Retain the verified original crate archive"),
        "all-builds-dist-sdist": (SDIST_JOB, "Upload sdist artifact (for all builds - general purpose)"),
        "quprs-native-rust-source-candidate": (SDIST_JOB, "Upload shared native Rust source candidate"),
        "quprs-registry-notice-payload": (SDIST_JOB, "Upload shared registry notice payload"),
    }
    for os in ("ubuntu-latest", "macos-15"):
        artifacts[f"quprs-sdist-smoke-{os}-3.12"] = (f"Installed artifacts / Sdist smoke ({os}, py3.12)", "Upload exact sdist smoke receipt")
    for os in PLATFORMS:
        builder = wheel_prefix(os) + "Build wheels on " + os
        jobs.append(builder)
        artifacts["all-builds-dist-wheels-" + os] = (builder, "Upload wheel artifacts (for all builds - general purpose)")
        artifacts["quprs-wheel-linkage-" + os] = (builder, "Upload exact wheel linkage evidence")
        for py in PYTHONS:
            source = f"Source correctness / build ({py}, {os})"
            jobs.extend((source, wheel_prefix(os) + f"Wheel smoke ({os}, py{py})"))
            artifacts[f"pytest-results-xml-{os}-{py}"] = (source, "Upload pytest XML results")
            artifacts[f"quprs-wheel-smoke-{os}-{py}"] = (wheel_prefix(os) + f"Wheel smoke ({os}, py{py})", "Upload exact wheel smoke receipt")
    return sorted(jobs), artifacts


def transport_name(logical, attempt):
    # All required slots use the original producer attempt, never the aggregation attempt.
    require(positive(attempt), "transport attempt")
    return f"{logical}-attempt-{attempt}"


def artifact_pages(api, endpoint):
    rows, total = [], None
    for page in range(1, 1001):
        result = api.json(f"{endpoint}/artifacts?per_page=100&page={page}")
        if total is None:
            total = result["total_count"]
        batch = result["artifacts"]
        require(type(total) is int and total >= 0 and result["total_count"] == total
                and isinstance(batch, list) and len(batch) <= 100, "artifact pagination")
        rows.extend(batch)
        require(len(rows) <= total, "artifact inventory overflow")
        if len(rows) == total:
            require(len({a["id"] for a in rows}) == total, "duplicate artifact ID")
            return rows
        require(len(batch) == 100, "incomplete artifact inventory")
    raise ValueError("artifact pagination limit")


def compile_policy(api, request, trusted_request_sha):
    require(digest(trusted_request_sha) and sha(canonical(request)) == trusted_request_sha, "untrusted run request")
    require(set(request) == {"schema", "run_id", "run_attempt", "workflow_id", "head_sha", "event"}
            and type(request["schema"]) is int and request["schema"] == 1, "run request schema")
    require(request["event"] in ("pull_request", "workflow_dispatch"), "unexpected candidate event")
    jobs, artifacts = required_inventory()
    p = {k: v for k, v in request.items() if k != "schema"}
    p.update(repository=REPOSITORY, repository_id=REPOSITORY_ID, workflow_path=WORKFLOW,
             required_jobs=jobs, artifacts=[])
    require(all(positive(p[k]) for k in ("run_id", "run_attempt", "workflow_id")), "run IDs")
    root = f"repos/{REPOSITORY}/actions/runs/{p['run_id']}"
    run_identity(api.json(root), p, p["run_attempt"], True)
    attempts = []
    for number in range(1, p["run_attempt"] + 1):
        endpoint = f"{root}/attempts/{number}"
        run_identity(api.json(endpoint), p, number, number == p["run_attempt"])
        attempts.append(attempt_jobs(api, endpoint))
    selected = select_jobs(p, attempts)
    rows = artifact_pages(api, root)
    for logical, (job_name, upload_step) in sorted(artifacts.items()):
        job = selected[job_name]
        name = transport_name(logical, job["run_attempt"])
        # Previous executions may leave immutable artifacts. Only this producer's
        # actual interval is eligible; ambiguity is never resolved by newest ID.
        eligible = [a for a in rows if a["name"] == name and
                    timestamp(job["started_at"]) <= timestamp(a["created_at"]) <= timestamp(job["completed_at"])]
        require(len(eligible) == 1, "missing or ambiguous current artifact: " + name)
        a = eligible[0]
        link = a["workflow_run"]
        value = a["digest"]
        require(a["expired"] is False and positive(a["id"]) and isinstance(value, str)
                and value.startswith("sha256:") and digest(value[7:]) and link["id"] == p["run_id"]
                and link["head_sha"] == p["head_sha"] and link["repository_id"] == link["head_repository_id"] == REPOSITORY_ID,
                "untrusted artifact: " + name)
        p["artifacts"].append(dict(id=a["id"], name=name, zip_sha256=value[7:], job=job_name, upload_step=upload_step))
    validate_policy(p)
    run_identity(api.json(root), p, p["run_attempt"], True)
    return p


def acquire_candidate(api, request, trusted_request_sha, output):
    """Discover immutable IDs then recheck original jobs/logs and ZIP bytes."""
    policy = compile_policy(api, request, trusted_request_sha)
    return collect(api, policy, output)


def verify_resolved_dependencies(env, expected_version=None):
    from ci_native_matrix_fingerprint import resolved_packages
    rows = env.get('resolved_python_packages')
    require(isinstance(rows, list) and rows and resolved_packages(canonical(rows).decode()) == rows,
            'resolved dependency inventory missing or noncanonical')
    require(env.get('resolved_python_packages_sha256') == sha(canonical(rows)),
            'resolved dependency inventory digest mismatch')
    versions = {row['name']: row['version'] for row in rows}
    require({'quprs', 'pip', 'pytest', 'maturin'} <= set(versions),
            'resolved dependency inventory missing required packages')
    if expected_version is not None:
        require(versions['quprs'] == expected_version, 'installed source version mismatch')


def verify_source_slot(raw_xml, report, witness, os_name, python, tree, revision, contract_sha, audit_xml, *, require_complete_science=True, require_resolved_dependencies=False, expected_version=None, expected_event_sha=None):
    """Replay actual JUnit and environment facts, never promote partial science to PASS."""
    import xml.etree.ElementTree as ET
    expected_os = 'Linux' if os_name.startswith('ubuntu') else 'macOS'
    expected_arch = 'ARM64' if os_name in ('ubuntu-24.04-arm', 'macos-15') else 'X64'
    require(witness['schema'] == 1 and witness['slot'] == f'{python}|{os_name}'
            and witness['job_step_status'] == 'success' and witness['complete'] is True
            and witness['reuse_decision'] == 'NOT_CERTIFIED', 'source slot witness incomplete')
    source, env = witness['source'], witness['environment']
    require(source['tree'] == tree and source['contract_sha256'] == contract_sha
            and source['submodule_sha256'] == sha(b'')
            and source['command_contract'] == 'native-16-python-4-rust-source-v3', 'source contract mismatch')
    require(env['runner_os'] == expected_os and env['runner_arch'] == expected_arch
            and env['python'].startswith(python + '.') and env['image_os'] and env['image_version']
            and digest(env['rustc_sha256']) and digest(env['pip_sha256'])
            and all(env['native_libs'].get(n) for n in ('gmp','mpfr')), 'source environment mismatch')
    if require_resolved_dependencies or 'resolved_python_packages' in env or 'resolved_python_packages_sha256' in env:
        verify_resolved_dependencies(env, expected_version)
    prov = report['provenance']
    actual_checkout = prov.get('checkout_sha')
    if require_resolved_dependencies or actual_checkout is not None:
        import re
        require(actual_checkout == revision and isinstance(prov['github_sha'], str)
                and re.fullmatch(r'[0-9a-f]{40}', prov['github_sha']), 'JUnit checkout provenance mismatch')
    else:
        require(prov['github_sha'] == revision, 'JUnit producer provenance mismatch')
    if expected_event_sha is not None:
        require(prov['github_sha'] == expected_event_sha, 'JUnit event SHA mismatch')
    require(prov['runner_os'] == expected_os and prov['runner_arch'] == expected_arch
            and prov['python'] == env['python'] and prov['runner_image'] == env['image_os']
            and prov['runner_image_version'] == env['image_version'], 'JUnit producer provenance mismatch')
    root = ET.fromstring(raw_xml)
    suites = [root] if root.tag == 'testsuite' else list(root.findall('testsuite'))
    require(suites, 'missing JUnit suite')
    cases = list(root.iter('testcase'))
    skipped = sum(c.find('skipped') is not None for c in cases)
    require(len(cases) > skipped and all(c.find('failure') is None and c.find('error') is None for c in cases)
            and sum(int(s.attrib['tests']) for s in suites) == len(cases)
            and sum(int(s.attrib['skipped']) for s in suites) == skipped
            and all(int(s.attrib['failures']) == int(s.attrib['errors']) == 0 for s in suites), 'JUnit result mismatch')
    recomputed = audit_xml(raw_xml)
    require({k:v for k,v in report.items() if k != 'provenance'} == {k:v for k,v in recomputed.items() if k != 'provenance'}, 'science report differs from JUnit')
    counts = report['counts']
    require(report['expected'] == report['observed'] == 32 and report['ganak_distribution'] == 'PASS'
            and not report['problems'], 'source science evidence incomplete')
    if require_complete_science:
        require(report['status'] == 'COMPLETE' and counts['PASS'] == 32, 'source science not reusable')
    else:
        require(report['status'] in ('COMPLETE','INCONCLUSIVE_RESOURCE','PARTIAL_SKIP')
                and not counts.get('FAIL', 0) and not counts.get('ERROR', 0)
                and sum(counts.get(k, 0) for k in ('PASS','INCONCLUSIVE_RESOURCE','SKIP')) == 32,
                'source correctness evidence blocked')
    return dict(tests=len(cases), skipped=skipped, junit_sha256=sha(raw_xml), environment_sha256=sha(canonical(env)),
                science_status=report['status'], science_counts=counts)


def verify_release_ready_replay(folder, request, trusted_request_sha, *, require_complete_science=True, require_resolved_dependencies=False):
    """Read-only replay of an original complete Release-Ready producer, no skip authority."""
    import hashlib
    from pathlib import Path
    import subprocess
    import tempfile
    from check_benchmark_evidence import audit
    from release_collect import open_zip
    from release_native_chain import verify_native_chain
    from release_evidence import load
    current_tree = subprocess.check_output(['git','rev-parse','HEAD^{tree}'], text=True).strip()
    require(current_tree == request['tree'], 'Release-Ready replay requires exact source tree')
    contract_sha = sha(Path('.github/workflows/pytest.yml').read_bytes())
    expected_version = None
    if require_resolved_dependencies:
        from release_version import verify_source
        _, expected_version = verify_source()
    native = verify_native_chain(folder, request, trusted_request_sha)
    receipt = load((folder/'acquisition-receipt.json').read_bytes())
    require(sha(canonical(receipt)) == request['acquisition_sha256'], 'acquisition changed')
    from produce_release_seal import RECIPE
    recipes = [r for r in receipt['artifacts'] if r['name'] == transport_name('quprs-release-recipe', r['producer_attempt'])]
    require(len(recipes)==1, 'missing tracked recipe producer')
    row=recipes[0]
    with (folder/f"{row['id']}.zip").open('rb') as stream:
        require(hashlib.file_digest(stream,'sha256').hexdigest()==row['zip_sha256'], 'recipe ZIP changed')
        stream.seek(0)
        with open_zip(stream) as z:
            require(set(z.namelist())==RECIPE|{'promotion-checkout.json'}, 'tracked recipe inventory')
            require(all(z.getinfo(n).file_size<=16*1024*1024 for n in z.namelist()), 'tracked recipe member size')
            require(all(z.read(n)==Path(n).read_bytes() for n in RECIPE), 'tracked recipe bytes mismatch')
            proof=load(z.read('promotion-checkout.json'))
    require(set(proof)=={'schema','status','event','event_sha','revision','tree','base'} and type(proof['schema']) is int and proof['schema']==1
            and proof['status']=='PROMOTION_CHECKOUT_VERIFIED_ONLY' and proof['revision']==request['revision']
            and proof['tree']==current_tree and proof['event'] in ('pull_request','workflow_dispatch'), 'promotion proof identity')
    import re
    require(isinstance(proof['event_sha'],str) and re.fullmatch(r'[0-9a-f]{40}',proof['event_sha']), 'promotion event SHA')
    if proof['event']=='workflow_dispatch':
        require(proof['event_sha']==request['revision'] and proof['base']=='', 'manual promotion proof')
    else:
        require(isinstance(proof['base'],str) and re.fullmatch(r'[0-9a-f]{40}',proof['base'])
                and subprocess.run(['git','merge-base','--is-ancestor',proof['base'],request['revision']]).returncode==0, 'promotion base proof')
    slots = {}
    with tempfile.TemporaryDirectory(prefix='quprs-ready-replay-') as tmp:
        junit = Path(tmp)/'junit.xml'
        def audit_xml(raw):
            junit.write_bytes(raw)
            return audit(junit, Path('test/_benchmark_cases.py'), require_ganak_distribution=True)
        for os_name in PLATFORMS:
            for python in PYTHONS:
                logical = f'pytest-results-xml-{os_name}-{python}'
                found = [r for r in receipt['artifacts'] if r['name'] == transport_name(logical, r['producer_attempt'])]
                require(len(found) == 1, 'missing source slot')
                row = found[0]
                with (folder/f"{row['id']}.zip").open('rb') as stream:
                    require(hashlib.file_digest(stream,'sha256').hexdigest() == row['zip_sha256'], 'source ZIP changed')
                    stream.seek(0)
                    with open_zip(stream) as z:
                        require(set(z.namelist()) == {'pytest-results.xml','benchmark-evidence.json','native-matrix-evidence.json'}, 'source ZIP inventory')
                        require(all(z.getinfo(n).file_size <= 64*1024*1024 for n in z.namelist()), 'source evidence size')
                        facts = verify_source_slot(z.read('pytest-results.xml'),load(z.read('benchmark-evidence.json')),
                                                   load(z.read('native-matrix-evidence.json')),os_name,python,current_tree,
                                                   request['revision'],contract_sha,audit_xml, require_complete_science=require_complete_science, require_resolved_dependencies=require_resolved_dependencies, expected_version=expected_version, expected_event_sha=proof['event_sha'])
                slots[f'{python}|{os_name}'] = dict(facts, artifact_id=row['id'], job_id=row['job_id'], attempt=row['producer_attempt'])
    return dict(schema=1,status='RELEASE_READY_REPLAY_VERIFIED_ONLY',tree=current_tree,revision=request['revision'],
                run_id=request['run_id'],run_attempt=request['run_attempt'],acquisition_sha256=request['acquisition_sha256'],
                source=slots,promotion_checkout=proof,native_chain=native,native_chain_sha256=sha(canonical(native)),distribution_authorized=False,publication_authorized=False)


def main():
    import argparse
    from pathlib import Path
    from release_acquire import GitHubReadOnly
    from release_evidence import load
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('acquire','verify-ready'))
    parser.add_argument('--request', required=True, type=Path)
    parser.add_argument('--request-sha256', required=True)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    request = load(args.request.read_bytes())
    if args.command == 'acquire':
        acquire_candidate(GitHubReadOnly(), request, args.request_sha256, args.directory)
    else:
        require(args.output is not None, 'replay output required')
        result = verify_release_ready_replay(args.directory, request, args.request_sha256)
        with args.output.open('xb') as f:
            f.write(canonical(result) + b'\n')


if __name__ == '__main__':
    main()
