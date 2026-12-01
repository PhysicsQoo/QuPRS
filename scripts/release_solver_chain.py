"""Bind actual solver inputs, repaired wheel members and reviewed historical toolchains.
No third-party rebuild, publication authority, or claim of mathematical binary equivalence.
"""
import re
from pathlib import Path

from release_evidence import canonical, digest, require, sha
from install_gpmc_release import read_pins, verify_archive, SOURCE_COMMIT

TARGETS = {'ubuntu-latest': ('linux', 'x86_64'),
           'ubuntu-24.04-arm': ('linux', 'aarch64'),
           'macos-15-intel': ('macos', 'x86_64'),
           'macos-15': ('macos', 'aarch64')}
MACS = {os for os, target in TARGETS.items() if target[0] == 'macos'}
ARCHIVE = 'gpmc-upstream.tar.gz'
GANAK_SOURCE = 'b4ca02f78301aadeb7fa9acb5ed1524dc3fa0281'


def ganak_pins(path):
    rows = {}
    for line in path.read_text(encoding='ascii').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        system, arch, name, archive, exe = line.split()
        require((system, arch) not in rows and digest(archive) and digest(exe), 'Ganak pin inventory')
        rows[system, arch] = (name, archive, exe)
    require(set(TARGETS.values()) <= set(rows), 'Ganak platform pin missing')
    return rows


def original_gpmc_archive(root, capture):
    target = {'x86_64-apple-darwin': ('macos','x86_64'),
              'aarch64-apple-darwin': ('macos','aarch64')}.get(capture['details']['target'])
    require(target is not None and capture['details']['gpmc_route'] == 'upstream-release', 'GPMC upstream capture target')
    name, pin = read_pins(root/'src/QuPRS/utils/gpmc-release.txt')[target]
    path = root/'rust/target/gpmc-release-cache'/name
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 20_000_000, 'GPMC original cache missing')
    data = path.read_bytes()
    _, h = verify_archive(data, *target, pin)
    require(h == capture['input_sha256']['gpmc'], 'GPMC cached input mismatch')
    return data


def verify_inputs(os, env, native, linkage, log, root, upstream_archive=None):
    system, arch = TARGETS[os]
    inputs = env['input_sha256']
    pins = root/'src/QuPRS/utils'
    require(set(inputs) == {'gpmc','ganak','gpmc-pin','ganak-pin'} and all(digest(v) for v in inputs.values()), 'solver capture inputs')
    for name in ('gpmc','ganak'):
        require(inputs[name+'-pin'] == sha((pins/(name+'-release.txt')).read_bytes()), 'solver pin bytes mismatch')
    target = {'linux': {'x86_64':'x86_64-unknown-linux-gnu','aarch64':'aarch64-unknown-linux-gnu'},
              'macos': {'x86_64':'x86_64-apple-darwin','aarch64':'aarch64-apple-darwin'}}[system][arch]
    require(env['details']['target'] == target, 'solver target mismatch')
    output = {}
    for name in ('gpmc','ganak'):
        members = [n for n in native if Path(n).name == name]
        require(members == ['QuPRS/utils/wmc_tools/'+name], 'solver wheel inventory')
        output[name] = native[members[0]]
        require(digest(output[name]), 'solver wheel digest')
    ganak_name, ganak_archive, ganak_exe = ganak_pins(pins/'ganak-release.txt')[system,arch]
    require(inputs['ganak'] == output['ganak'] == ganak_exe, 'Ganak upstream/input/output mismatch')
    route = env['details']['gpmc_route']
    text = re.sub(r'\x1b\[[0-9;]*m', '', log.decode('utf-8', errors='strict'))
    gpmc_member = next((m for m in linkage['wheels'][0]['native'] if m['member'] == 'QuPRS/utils/wmc_tools/gpmc'), None)
    require(gpmc_member is not None and gpmc_member['sha256'] == output['gpmc'], 'GPMC linkage output mismatch')
    dynamic = gpmc_member['dynamic_linkage']
    if system == 'macos':
        require(route == 'upstream-release' and isinstance(upstream_archive, bytes), 'GPMC upstream archive required')
        asset, archive_sha = read_pins(pins/'gpmc-release.txt')[system,arch]
        _, exe = verify_archive(upstream_archive, system, arch, archive_sha)
        require(inputs['gpmc'] == exe, 'GPMC upstream executable mismatch')
        require(re.search(r'\+ delocate-wheel --require-archs '+('arm64' if arch=='aarch64' else 'x86_64')+r' -w ', text), 'GPMC macOS repair command missing')
        if inputs['gpmc'] != output['gpmc']:
            require('Modifying install name in QuPRS/utils/wmc_tools/gpmc' in text, 'GPMC macOS repair observation missing')
        for lib in ('libmpfr.6.dylib','libgmpxx.4.dylib','libgmp.10.dylib'):
            require('@loader_path/../../.dylibs/'+lib in dynamic and 'QuPRS/.dylibs/'+lib in native, 'GPMC macOS bundled linkage missing')
        gpmc = dict(route=route, source=SOURCE_COMMIT, archive=asset, archive_sha256=archive_sha, repair='delocate-wheel')
    else:
        require(route == 'local-pinned-source' and upstream_archive is None, 'GPMC Linux route mismatch')
        require('GPMC manylinux native source build verified v1.0.2 source SHA' in text and
                re.search(r'auditwheel repair -w [^\n]+\.whl', text), 'GPMC Linux build/repair observation missing')
        compiler = env['tools'].get('CMAKE_CXX_COMPILER', {})
        require(compiler.get('version') and digest(compiler.get('executable_sha256')), 'GPMC configured CXX missing')
        require('$ORIGIN/../../../quprs.libs' in dynamic, 'GPMC Linux bundled linkage missing')
        for lib in ('libmpfr','libgmpxx','libgmp'):
            candidates = [n for n in native if n.startswith('quprs.libs/'+lib+'-')]
            require(len(candidates)==1 and Path(candidates[0]).name in dynamic, 'GPMC Linux bundled dependency missing')
        gpmc = dict(route=route, source=SOURCE_COMMIT, repair='auditwheel', compiler=compiler)
    gpmc.update(input_sha256=inputs['gpmc'], output_sha256=output['gpmc'])
    ganak = dict(source=GANAK_SOURCE, archive=ganak_name, archive_sha256=ganak_archive,
                 input_sha256=ganak_exe, output_sha256=output['ganak'])
    return dict(gpmc=gpmc, ganak=ganak, job_log_sha256=sha(log))


def verify_historical_review(row, solver, facts):
    """Reviewed log excerpts are historical observations, never fresh compiler attestations."""
    required = MACS if solver == 'gpmc' else set(TARGETS)
    source = SOURCE_COMMIT if solver == 'gpmc' else GANAK_SOURCE
    repo = 'PhysicsQoo/GPMC' if solver == 'gpmc' else 'meelgroup/ganak'
    require(set(row) == {'schema','status','solver','repository','source','run_id','release_id','handoff_job_id','platforms'}
            and row['schema'] == 1 and row['status'] == 'HISTORICAL_UPSTREAM_LOG_OBSERVATIONS_ONLY'
            and row['solver'] == solver and row['repository'] == repo and row['source'] == source
            and all(type(row[k]) is int and row[k]>0 for k in ('run_id','release_id','handoff_job_id'))
            and set(row['platforms']) == required, 'upstream reviewed identity')
    for os in required:
        p = row['platforms'][os]
        actual = facts[os][solver]
        require(set(p) == {'job_id','archive','archive_sha256','compiler_log','source_log','handoff_log','producer_artifact_id','producer_zip_sha256','handoff_digest_log'}
                and type(p['job_id']) is int and p['job_id']>0
                and (p['archive'],p['archive_sha256']) == (actual['archive'],actual['archive_sha256'])
                and re.search(r'The CXX compiler identification is (?:AppleClang|GNU|Clang) [0-9.]+$',p['compiler_log'])
                and source in p['source_log'] and p['archive'] in p['handoff_log']
                and type(p['producer_artifact_id']) is int and p['producer_artifact_id'] > 0
                and digest(p['producer_zip_sha256']) and p['producer_zip_sha256'] in p['handoff_digest_log'],
                'upstream reviewed platform mismatch')
        if solver == 'gpmc':
            require(p['archive_sha256'] in p['handoff_log'], 'GPMC publication digest observation')
    return sha(canonical(row))
