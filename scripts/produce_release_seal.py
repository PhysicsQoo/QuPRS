"""Produce a non-authorizing seal from an independently pinned review request.

The review request and acquisition policies are trust inputs from a protected
caller, never generated from unreviewed candidate artifacts. This initial
production route requires fresh evidence, not automatic historical reuse.
"""
import argparse
from pathlib import Path
import re
import subprocess
import hashlib
from contextlib import contextmanager
import tempfile

from release_evidence import canonical, digest, load, require, sha

REPO = 'PhysicsQoo/QuPRS'
PLATFORMS = ('ubuntu-latest', 'ubuntu-24.04-arm', 'macos-15-intel', 'macos-15')
PYTHONS = ('3.11', '3.12', '3.13', '3.14')
CHECKS = {'source-matrix', 'installed-matrix', 'native-chain', 'final-delivery',
          'toolchain', 'license', 'corresponding-source', 'relink', 'policy'}
RECIPE = {'.github/workflows/release-ready-main.yml', '.github/workflows/release-artifact-ci.yml',
          '.github/workflows/platform-wheel-ci.yml', '.github/workflows/pytest.yml',
          'pyproject.toml', 'rust/Cargo.lock', 'rust/Cargo.toml',
          'rust/quprs/Cargo.lock', 'scripts/ci_native_matrix_fingerprint.py',
          'scripts/release_candidate_policy.py', 'scripts/release_solver_chain.py',
          'scripts/verify_release_checkout.py', 'scripts/check_benchmark_evidence.py',
          'scripts/produce_release_seal.py', 'scripts/release_native_chain.py',
          'scripts/release_acquire.py', 'scripts/release_package_matrix.py', 'scripts/release_seal.py',
          'scripts/release_version.py',
          'releases/upstream-gpmc-toolchain.json', 'releases/upstream-ganak-toolchain.json',
          'rust/quprs/build.rs', 'scripts/capture_release_toolchain.py', 'scripts/fetch_gpmc_wheel_source.sh',
          'scripts/install_gpmc_release.py', 'src/QuPRS/utils/gpmc-release.txt', 'src/QuPRS/utils/ganak-release.txt',
          '.github/workflows/browser-workbench.yml', 'scripts/web/build-counter.sh', 'scripts/web/rawmocs-release.json'}


ASSEMBLY_FILES = {
    ".github/workflows/fixed-host-solver-validation.yml",
    "scripts/verify_native_relink.py", "scripts/stage_v0182_source_assembly.py",
    "scripts/prepare_browser_core_vendor.py", "scripts/prepare_external_relink_sources.py",
    "scripts/replay_v0182_delivery.py", "scripts/stage_v0182_final_delivery.py",
    "scripts/release_relink_delta.py", "scripts/prepare_admitted_release.py",
    "scripts/release_delivery.py", "scripts/produce_release_seal.py", "scripts/release_seal.py",
    "scripts/test_produce_release_seal.py", "scripts/test_release_relink_delta.py",
    "scripts/replay_v0182_admission.py",
}


def assembly_identities(request, p):
    """Independent request pins each actual producer, not a rewritten HEAD."""
    policies = request["acquisition_policies"]
    heads = {n: row["head_sha"] for n,row in policies.items()}
    different = {n for n,h in heads.items() if h != p["head_sha"]}
    if not different:
        require("assembly" not in request and "acquisition_heads" not in p, "unexpected assembly identity")
        return
    require(p.get("acquisition_heads") == heads and set(request.get("assembly", {})) == different
            and "ready" not in different, "assembly acquisition identity")
    for label in different:
        row = request["assembly"][label]
        require(set(row)=={"head_sha","tree_sha","files"} and row["head_sha"]==heads[label]
                and re.fullmatch(r"[a-f0-9]{40}",row["head_sha"])
                and re.fullmatch(r"[a-f0-9]{40}",row["tree_sha"])
                and row["files"] and set(row["files"])<=ASSEMBLY_FILES
                and all(digest(h) for h in row["files"].values()),"assembly source pin")
        require(policies[label]["workflow_path"]==".github/workflows/fixed-host-solver-validation.yml"
                and policies[label]["event"]=="push" and policies[label]["workflow_path"] in row["files"],
                "assembly producer route")


def verify_assembly_sources(request, head):
    """Review the exact bounded producer diff against the frozen engineering checkout."""
    for label,row in request.get("assembly",{}).items():
        rev=row["head_sha"]
        require(subprocess.check_output(["git","rev-parse",rev+"^{tree}"],text=True).strip()==row["tree_sha"],
                "assembly tree "+label)
        subprocess.run(["git","merge-base","--is-ancestor",head,rev],check=True)
        paths=subprocess.check_output(["git","diff","--name-only","--no-renames",head,rev],text=True).splitlines()
        require(set(paths)==set(row["files"]) and len(paths)==len(set(paths)),"assembly diff "+label)
        for path,h in row["files"].items():
            require(sha(subprocess.check_output(["git","show",rev+":"+path]))==h,"assembly recipe "+path)


def verify_ready_binding(r, native, acquired, receipt, stage, binding):
    """Accept only original Ready bytes or their verified notice-only successor."""
    from release_candidate_policy import transport_name
    from release_collect import open_zip
    from release_delivery import verify_notice_binding
    original = {row["wheel"]:row for row in native["wheels"].values()}
    require(set(r["wheels"])==set(original),"Ready wheel inventory")
    if all(row["sha256"]==original[n]["sha256"] for n,row in r["wheels"].items()):
        return {}
    require(binding["tree"]==r["engineering_tree"] and binding["revision"]==r["revision"]
            and len(binding["wheels"])==4,"notice binding inventory")
    rows={row["wheel"]:row for row in binding["wheels"]}
    require(set(rows)==set(original),"notice binding wheel set")
    result={}
    for os,row in native["wheels"].items():
        n=row["wheel"];pin=r["wheels"][n];b=rows[n]
        require(pin["original_sha256"]==row["sha256"]==b["versioned_wheel"]
                and pin["sha256"]==b["staged_wheel_sha256"] and pin["platform"]==b["platform"],
                "original to notice-bound request")
        logical="all-builds-dist-wheels-"+os
        selected=[v for v in receipt["artifacts"] if v["name"]==transport_name(logical,v["producer_attempt"])]
        require(len(selected)==1,"original wheel producer")
        with open_zip(acquired/f'{selected[0]["id"]}.zip') as z:
            data=z.read(n)
        result[n]=verify_notice_binding(data,(stage/"python"/n).read_bytes(),b,binding,
                    r["revision"],r["engineering_tree"],native["source"]["sha256"])
    return result


def validate_review(request, pin):
    require(digest(pin) and sha(canonical(request)) == pin, 'independent review request pin')
    fields = {'schema', 'version', 'policy', 'acquisition_policies', 'ready_request', 'delivery'}
    require(set(request) in (fields, fields | {'assembly'})
            and type(request['schema']) is int and request['schema'] == 1, 'review request schema')
    require(re.fullmatch(r'\d+\.\d+\.\d+', request['version']), 'stable version')
    p, ready, delivery = request['policy'], request['ready_request'], request['delivery']
    require(p['repository'] == REPO and p['head_sha'] == ready['revision'] == ready['head_sha']
            and p['tree_sha'] == ready['tree'] and p['historical'] is None, 'exact fresh engineering identity')
    require(delivery['version'] == request['version'] and delivery['distribution_authorized'] is False
            and delivery['publication_authorized'] is False, 'delivery candidate authority')
    require(set(p['acquisitions']) == set(request['acquisition_policies']) and 'ready' in p['acquisitions']
            and p['acquisitions']['ready'] == ready['acquisition_sha256'], 'review acquisition inventory')
    for label, policy in request['acquisition_policies'].items():
        require(re.fullmatch(r'[a-z][a-z0-9_-]*', label) and policy['repository'] == REPO, 'review acquisition identity')
    assembly_identities(request,p)
    require(set(p['components']) == {'release'}, 'required release component')
    component = p['components']['release']; closure = component['closure']
    require(set(component['checks']) == CHECKS and len(component['checks']) == len(CHECKS)
            and component['fresh_witness'] is not None, 'required fresh reviewed checks')
    require(set(closure) == {'binary', 'source', 'recipe', 'toolchain', 'policy'}, 'five dimensions required')
    require(closure['binary'] == p['assets'], 'complete final binary inventory')
    require({'sdist', 'native-source', 'registry-notices', 'corresponding-source', 'relink-witness'} <= set(closure['source']), 'source closure incomplete')
    from release_solver_chain import MACS
    require({f'gpmc-upstream-{os}' for os in MACS} <= set(closure['source']), 'GPMC archive source closure incomplete')
    require(RECIPE <= set(closure['recipe']), 'recipe closure incomplete')
    toolchain = {f'wheel-{os}' for os in PLATFORMS} | {f'source-{os}-{py}' for os in PLATFORMS for py in PYTHONS} | {'sdist', 'crate', 'browser-core', 'browser-counter', 'browser-rawmocs', 'gpmc', 'ganak'}
    toolchain |= {f'wheel-{os}-environment' for os in PLATFORMS} | {'sdist-environment'}
    require(toolchain <= set(closure['toolchain']), 'toolchain closure incomplete')
    checks = {'reviewed-policy', 'release-request', 'final-delivery', 'license-review', 'source-review', 'relink-review', 'promotion-checkout'}
    checks |= {f'junit-{os}-{py}' for os in PLATFORMS for py in PYTHONS}
    checks |= {f'wheel-smoke-{os}-{py}' for os in PLATFORMS for py in PYTHONS}
    checks |= {f'sdist-smoke-{os}' for os in ('ubuntu-latest', 'macos-15')}
    require(checks <= set(closure['policy']), 'policy/evidence closure incomplete')
    capture_names = {f'wheel-{os}' for os in PLATFORMS} | {'sdist', 'browser-core', 'browser-counter', 'browser-rawmocs', 'gpmc', 'ganak'}
    require(len({tuple(closure['toolchain'][n]) for n in capture_names}) == len(capture_names), 'duplicate toolchain capture')
    return p


def verify_toolchain_record(row, name, revision, tree, binaries):
    require(set(row) == {'schema', 'status', 'component', 'revision', 'tree', 'binary_sha256', 'tools'}
            and type(row['schema']) is int and row['schema'] == 1 and row['status'] == 'TOOLCHAIN_CAPTURED_ONLY'
            and row['component'] == name and (row['revision'], row['tree']) == (revision, tree), 'toolchain capture identity')
    require(binaries and row['binary_sha256'] == binaries and all(digest(h) for h in binaries.values()), 'toolchain binary binding')
    require(isinstance(row['tools'], dict) and row['tools'] and all(isinstance(k, str) and k and digest(v) for k,v in row['tools'].items()), 'toolchain tool inventory')


def ready_bindings(policy, receipt):
    """Prohibit replacing any required source/smoke evidence with another slot."""
    from release_candidate_policy import transport_name
    closure = policy['components']['release']['closure']
    def ref(logical, member):
        rows = [r for r in receipt['artifacts'] if r['name'] == transport_name(logical, r['producer_attempt'])]
        require(len(rows) == 1, 'missing ready slot: ' + logical)
        return ['ready', rows[0]['id'], member]
    require(closure['policy']['promotion-checkout'] == ref('quprs-release-recipe','promotion-checkout.json'), 'promotion proof producer mismatch')
    for path in RECIPE:
        require(closure['recipe'][path] == ref('quprs-release-recipe', path), 'tracked recipe producer mismatch')
    for solver in ('gpmc','ganak'):
        require(closure['toolchain'][solver] == ref('quprs-release-recipe', f'releases/upstream-{solver}-toolchain.json'), 'upstream reviewed recipe producer mismatch')
    for os in PLATFORMS:
        for py in PYTHONS:
            logical = f'pytest-results-xml-{os}-{py}'
            require(closure['policy'][f'junit-{os}-{py}'] == ref(logical, 'pytest-results.xml'), 'JUnit closure mismatch')
            require(closure['toolchain'][f'source-{os}-{py}'] == ref(logical, 'native-matrix-evidence.json'), 'source toolchain closure mismatch')
            require(closure['policy'][f'wheel-smoke-{os}-{py}'] == ref(f'quprs-wheel-smoke-{os}-{py}', 'package-smoke.json'), 'wheel smoke closure mismatch')
    for os in ('ubuntu-latest', 'macos-15'):
        require(closure['policy'][f'sdist-smoke-{os}'] == ref(f'quprs-sdist-smoke-{os}-3.12', 'package-smoke.json'), 'sdist smoke closure mismatch')
    require(closure['source']['native-source'] == ref('quprs-native-rust-source-candidate', 'quprs-native-rust-source-candidate.tar.gz')
            and closure['source']['registry-notices'] == ref('quprs-registry-notice-payload', 'notices.zip')
            and closure['toolchain']['crate'] == ref('quprs-crate-admission', 'crate-admission.json'), 'native source/toolchain closure mismatch')
    for component, logical in [('sdist', 'quprs-native-rust-source-candidate')] + [(f'wheel-{os}', f'quprs-wheel-linkage-{os}') for os in PLATFORMS]:
        require(closure['toolchain'][component] == ref(logical, 'toolchain-receipt.json')
                and closure['toolchain'][component+'-environment'] == ref(logical, 'toolchain-environment.json'), 'toolchain producer closure mismatch')
    from release_solver_chain import MACS, ARCHIVE
    for os in MACS:
        require(closure['source'][f'gpmc-upstream-{os}'] == ref(f'quprs-wheel-linkage-{os}', ARCHIVE), 'GPMC upstream archive closure mismatch')
    for logical, name in [('all-builds-dist-sdist', 'sdist'), ('quprs-crate-admission', 'crate')]:
        suffix = '.tar.gz' if name == 'sdist' else '.crate'
        assets = [n for n in policy['assets'] if n.startswith('quprs-') and not n.startswith('quprs-v') and n.endswith(suffix)]
        require(len(assets) == 1 and policy['assets'][assets[0]] == ref(logical, assets[0]), 'ready distribution closure mismatch')
        if name == 'sdist':
            require(closure['source']['sdist'] == policy['assets'][assets[0]], 'sdist source closure mismatch')


def produce(request, pin, folder, output):
    from release_acquire import GitHubReadOnly, collect
    from release_candidate_policy import verify_release_ready_replay
    from release_seal import seal, verify_staged_assets
    from release_collect import open_zip
    from prepare_admitted_release import read_request, collect_inputs, successful_run
    from release_delivery import stage_delivery
    p = validate_review(request, pin)
    revision = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
    tree = subprocess.check_output(['git','rev-parse','HEAD^{tree}'], text=True).strip()
    require((revision, tree) == (p['head_sha'], p['tree_sha']), 'review requires exact engineering checkout')
    require(not subprocess.check_output(['git','status','--porcelain','--untracked-files=no']), 'dirty engineering checkout')
    verify_assembly_sources(request, revision)
    folder.mkdir(parents=True, exist_ok=True)
    acquired = {}
    api = GitHubReadOnly()
    for label, policy in request['acquisition_policies'].items():
        target = folder / label
        if not target.exists():
            collect(api, policy, target)
        receipt = load((target/'acquisition-receipt.json').read_bytes())
        require(sha(canonical(receipt)) == p['acquisitions'][label]
                and receipt['policy_sha256'] == sha(canonical(policy)), 'acquisition review pin')
        acquired[label] = target
    @contextmanager
    def local_archive(pin, _root, label):
        rows = [(acquired[name], row, receipt['run_id']) for name in acquired
                for receipt in [load((acquired[name]/'acquisition-receipt.json').read_bytes())]
                for row in receipt['artifacts'] if row['id'] == pin['artifact_id']]
        require(len(rows) == 1, 'delivery input not uniquely acquired: ' + label)
        directory, row, run_id = rows[0]
        require(row['zip_sha256'] == pin['zip_sha256'] and run_id == pin['run_id'], 'delivery input pin mismatch')
        with (directory/f"{row['id']}.zip").open('rb') as stream:
            require(hashlib.file_digest(stream,'sha256').hexdigest() == pin['zip_sha256'], 'delivery ZIP changed')
            stream.seek(0)
            with open_zip(stream) as z:
                yield z

    ready = request['ready_request']
    facts = verify_release_ready_replay(acquired['ready'], ready, sha(canonical(ready)), require_complete_science=False, require_resolved_dependencies=True)
    require(facts['status'] == 'RELEASE_READY_REPLAY_VERIFIED_ONLY' and len(facts['source']) == 16, 'full Release-Ready replay required')
    ready_bindings(p, load((acquired['ready']/'acquisition-receipt.json').read_bytes()))
    # Existing independent witness checks and five-dimensional hashing remain the
    # sole seal algorithm. No candidate-generated PASS is synthesized here.
    result = seal(p, sha(canonical(p)), acquired)
    # Recipe bytes must be the actual tracked inputs of the engineering tree.
    for path in RECIPE:
        require(result['components']['release']['identity']['recipe'][path] == sha(Path(path).read_bytes()), 'recipe byte mismatch: ' + path)
    a = request['delivery']
    with tempfile.TemporaryDirectory(prefix='quprs-seal-delivery-') as tmp:
        root = Path(tmp); stage = root/'stage'
        r = read_request(a, root, archive_reader=local_archive)
        require(r['revision'] == revision and r['engineering_tree'] == tree and r['producer_run'] == ready['run_id'], 'delivery request/ready identity')
        native = facts['native_chain']
        require(native['source']['toolchain_capture'] and all(row['toolchain_capture'] for row in native['wheels'].values()), 'fresh build toolchain capture required')
        require(a['crate']['sha256'] == native['crate']['sha256'], 'delivery does not use admitted crate bytes')
        closure = p['components']['release']['closure']
        def bound(ref, aid, member):
            require(ref[1:] == [aid, member], 'reviewed delivery closure mismatch: ' + member)
        bound(closure['policy']['release-request'], a['request']['artifact_id'], f"v{a['version']}-release-request-candidate.json")
        bound(closure['policy']['final-delivery'], a['delivery']['artifact_id'], 'final-delivery-candidate.json')
        bound(closure['source']['corresponding-source'], r['inputs']['source']['artifact_id'], r['source_archive']['name'])
        bound(closure['source']['relink-witness'], r['inputs']['relink']['artifact_id'], 'relink-witness.json')
        collect_inputs(a, r, stage, root, archive_reader=local_archive)
        bp={**r['inputs']['binding'],'run_id':a['input_runs']['binding']}
        with local_archive(bp,root,'binding') as z:
            binding=load(z.read('versioned-binding.json'))
        result['notice_binding']=verify_ready_binding(r,native,acquired['ready'],load((acquired['ready']/'acquisition-receipt.json').read_bytes()),stage,binding)
        successful_run(a['delivery']['run_id'])
        with local_archive(a['delivery'], root, 'final-delivery') as z:
            delivery_receipt = stage_delivery(a, r, z, stage, review_only=True)
        verify_staged_assets(result, request['version'], stage, list(r['wheels']))
        expected_captures = {f'wheel-{os}': {row['wheel']:row['sha256']} for os,row in native['wheels'].items()}
        expected_captures['sdist'] = {r['sdist']['name']:r['sdist']['sha256']}
        # Bind actual browser producer records to the final site's WASM, not
        # a post-hoc compiler claim about the assembled delivery ZIP.
        from capture_release_toolchain import verify_browser_capture
        wasm = delivery_receipt['browser']['wasm']
        def wasm_sha(suffix):
            rows = [h for n,h in wasm.items() if n == suffix or n.endswith('/'+suffix)]
            require(len(rows) == 1, 'browser WASM inventory: '+suffix)
            return rows[0]
        def capture_member(name):
            label, aid, member = closure['toolchain'][name]
            with open_zip(acquired[label]/f'{aid}.zip') as z:
                require(z.getinfo(member).file_size <= 1024*1024, 'toolchain record size')
                raw = z.read(member)
            require(sha(raw) == result['components']['release']['identity']['toolchain'][name], 'toolchain capture changed')
            return raw
        for component, names in [('browser-core', ['pkg/quprs_web_bg.wasm']),
                                 ('browser-counter', ['engines/gpmc.wasm','engines/phase.wasm'])]:
            verify_browser_capture(load(capture_member(component)), component, r['dev_revision'], tree,
                                   {n:wasm_sha(n) for n in names})
        raw_pin = load(Path('scripts/web/rawmocs-release.json').read_bytes())
        provenance = capture_member('browser-rawmocs')
        require(sha(provenance) == raw_pin['assets']['wasm-provenance.json']['sha256'], 'upstream browser provenance pin')
        upstream = load(provenance)
        require(upstream['version'] == raw_pin['version'] and upstream['revision'] == raw_pin['revision']
                and upstream['distribution_sha256']['rawmocs.wasm'] == wasm_sha('rawmocs.wasm'), 'upstream browser WASM identity')
        from release_solver_chain import verify_inputs, verify_historical_review, MACS, ARCHIVE
        solver_facts = {}
        ready_receipt = load((acquired['ready']/'acquisition-receipt.json').read_bytes())
        for os, wheel in native['wheels'].items():
            aid = wheel['linkage_artifact_id']
            rows = [row for row in ready_receipt['artifacts'] if row['id'] == aid]
            require(len(rows) == 1, 'solver linkage producer missing')
            row = rows[0]
            log = api.get(f"repos/{REPO}/actions/jobs/{row['job_id']}/logs")
            require(sha(log) == row['job_log_sha256'], 'solver repair log changed')
            with (acquired['ready']/f'{aid}.zip').open('rb') as stream:
                require(hashlib.file_digest(stream, 'sha256').hexdigest() == row['zip_sha256'], 'solver linkage ZIP changed')
            with open_zip(acquired['ready']/f'{aid}.zip') as z:
                upstream_archive = None
                if os in MACS:
                    require(ARCHIVE in z.namelist() and z.getinfo(ARCHIVE).file_size <= 20_000_000, 'GPMC original archive missing or oversized')
                    upstream_archive = z.read(ARCHIVE)
                    require(sha(upstream_archive) == result['components']['release']['identity']['source'][f'gpmc-upstream-{os}'], 'GPMC upstream archive changed')
                solver_facts[os] = verify_inputs(os, load(z.read('toolchain-environment.json')), wheel['native'],
                                                  load(z.read('native-linkage.json')), log, Path('.'), upstream_archive)
        require(set(solver_facts) == set(PLATFORMS), 'solver platform inventory')
        for solver in ('gpmc','ganak'):
            raw = capture_member(solver)
            require(sha(raw) == sha(Path(f'releases/upstream-{solver}-toolchain.json').read_bytes()), 'upstream reviewed record differs from tracked source')
            verify_historical_review(load(raw), solver, solver_facts)
        result['solver_chain'] = solver_facts
        for name, binaries in expected_captures.items():
            label, aid, member = closure['toolchain'][name]
            with open_zip(acquired[label]/f'{aid}.zip') as z:
                require(z.getinfo(member).file_size <= 1024*1024, 'toolchain record size')
                raw = z.read(member)
            require(sha(raw) == result['components']['release']['identity']['toolchain'][name], 'toolchain capture changed')
            verify_toolchain_record(load(raw), name, revision, tree, binaries)
    result['release_ready_replay_sha256'] = sha(canonical(facts))
    result['source_science'] = {slot: {'status': row['science_status'], 'counts': row['science_counts']} for slot,row in facts['source'].items()}
    with output.open('xb') as stream:
        stream.write(canonical(result) + b'\n')
    print('ADMISSION_SEALED_ONLY', sha(canonical(result)), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--request-sha256', required=True)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    request=load(args.request.read_bytes())
    if request.get("mode")=="reviewed-replay":
        from seal_reviewed_replay import main as seal_replay
        seal_replay(request,args.request_sha256,args.output)
    else:
        produce(request, args.request_sha256, args.directory, args.output)


if __name__ == '__main__':
    main()
