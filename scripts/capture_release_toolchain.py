"""Capture the actual release producer environment; no publication authority.

Wheel capture runs inside Cargo's build script, not on the outer CI runner.
A capture records tools visible to that producer, not an exhaustive invocation
trace or the original compiler of a downloaded third-party executable.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(row):
    return json.dumps(row, sort_keys=True, separators=(',', ':')).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def command(*args):
    # Python closes the inherited jobserver descriptors. These read-only probes
    # must not advertise the now-unusable parent Cargo jobserver to child tools.
    env = {k: v for k, v in os.environ.items() if k not in ('CARGO_MAKEFLAGS', 'MAKEFLAGS', 'MFLAGS')}
    # In particular, rustc --print sysroot returns a machine-readable path on
    # stdout. Preserve diagnostics on stderr rather than concatenating them.
    return subprocess.check_output(args, text=True, env=env, timeout=30).strip()


def tool(name, *args, suite_version=False):
    path = shutil.which(name)
    require(path is not None, 'tool not found: ' + name)
    try:
        version = command(path, *args)
        version_source = 'executable'
    except subprocess.CalledProcessError:
        if not suite_version or platform.system() != 'Darwin':
            raise
        version = command('xcodebuild', '-version')
        version_source = 'xcode-suite'
    require(version, 'empty tool version: ' + name)
    return {'version': version, 'version_source': version_source, 'executable_sha256': file_sha(path)}


def git(root, ref):
    return command('git', '-c', 'safe.directory=' + str(root), '-C', str(root), 'rev-parse', ref)


def identity(root):
    return {'revision': git(root, 'HEAD'), 'tree': git(root, 'HEAD^{tree}')}


def write(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(canonical(row) + b'\n')



def cmake_compilers(cache):
    """Read configured languages, not unused -D compiler hints.

    GPMC v1.0.2 enables CXX only. CMake's generated compiler records
    prove which languages were configured; a cache entry alone does not.
    """
    values = {}
    text = cache.read_text(errors='strict')
    for language in ('C', 'CXX'):
        key = 'CMAKE_' + language + '_COMPILER'
        # Generated files are named CMakeCCompiler.cmake / CMakeCXXCompiler.cmake.
        records = list(cache.parent.glob('CMakeFiles/*/CMake' + language + 'Compiler.cmake'))
        if not records:
            continue
        require(len(records) == 1, 'ambiguous configured compiler: ' + key)
        matches = re.findall(r'^set\(' + key + r' "([^"\n]+)"\)$', records[0].read_text(errors='strict'), re.M)
        require(len(matches) == 1 and Path(matches[0]).is_absolute() and Path(matches[0]).is_file(),
                'configured compiler identity missing: ' + key)
        hints = re.findall(r'^' + key + r':(?:FILEPATH|STRING|UNINITIALIZED)=(.+)$', text, re.M)
        require(len(hints) == 1 and Path(hints[0]).resolve() == Path(matches[0]).resolve(),
                'CMake compiler cache mismatch: ' + key)
        values[key] = matches[0]
    require('CMAKE_CXX_COMPILER' in values, 'CMake CXX compiler identity missing')
    return values


def snapshot(root, kind, cmake_cache=None):
    require(kind in ('wheel', 'sdist'), 'capture kind')
    tools = {'python': tool(sys.executable, '--version'), 'maturin': tool('maturin', '--version')}
    details = {'system': platform.system(), 'machine': platform.machine(), 'platform': platform.platform()}
    inputs = {}
    if kind == 'wheel':
        for key, name, args in [('rustc', os.environ['RUSTC'], ('-vV',)), ('cargo', os.environ['CARGO'], ('--version',)),
                                ('cc', os.environ.get('CC', 'cc'), ('--version',)), ('ar', os.environ.get('AR', 'ar'), ('--version',)),
                                ('pkg-config', 'pkg-config', ('--version',))]:
            tools[key] = tool(name, *args, suite_version=(key == 'ar'))
        # rustup shims are not the compiler itself: also pin the selected sysroot executable.
        sysroot = Path(command(os.environ['RUSTC'], '--print', 'sysroot'))
        tools['rustc']['sysroot_executable_sha256'] = file_sha(sysroot / 'bin' / 'rustc')
        tools['cargo']['sysroot_executable_sha256'] = file_sha(sysroot / 'bin' / 'cargo')
        details['target'] = os.environ['TARGET']
        details['native_libs'] = {n: command('pkg-config', '--modversion', n) for n in ('gmp', 'mpfr')}
        require(all(details['native_libs'].values()), 'native library version missing')
        details['gpmc_route'] = 'local-pinned-source' if cmake_cache else 'upstream-release'
        if cmake_cache:
            values = cmake_compilers(cmake_cache)
            tools['cmake'] = tool('cmake', '--version')
            for key, name in values.items():
                tools[key] = tool(name, '--version')
        for n in ('gpmc', 'ganak'):
            path = root / 'src/QuPRS/utils/wmc_tools' / n
            inputs[n] = file_sha(path)
            inputs[n + '-pin'] = file_sha(root / 'src/QuPRS/utils' / (n + '-release.txt'))
    else:
        tools['build'] = {'version': importlib.metadata.version('build')}
    return dict(schema=1, status='PRODUCER_ENVIRONMENT_CAPTURED_ONLY', kind=kind,
                **identity(root), tools=tools, details=details, input_sha256=inputs)


def bind(raw, root, kind, component, folder):
    capture = json.loads(raw)
    require(capture['schema'] == 1 and capture['status'] == 'PRODUCER_ENVIRONMENT_CAPTURED_ONLY'
            and capture['kind'] == kind and all(capture[k] == v for k, v in identity(root).items()), 'capture checkout identity')
    require(component.startswith('wheel-') if kind == 'wheel' else component == 'sdist', 'capture component')
    tools = capture['tools']
    required = {'python', 'maturin'} | ({'rustc', 'cargo', 'cc', 'ar', 'pkg-config'} if kind == 'wheel' else {'build'})
    require(required <= set(tools) and all(v.get('version') for v in tools.values()), 'capture tool inventory')
    if kind == 'wheel':
        target = {'wheel-ubuntu-latest': 'x86_64-unknown-linux-gnu', 'wheel-ubuntu-24.04-arm': 'aarch64-unknown-linux-gnu',
                  'wheel-ubuntu-26.04-arm': 'aarch64-unknown-linux-gnu', 'wheel-macos-15-intel': 'x86_64-apple-darwin',
                  'wheel-macos-15': 'aarch64-apple-darwin'}
        require(target.get(component) == capture['details']['target'], 'capture target mismatch')
        require(set(capture['input_sha256']) == {'gpmc', 'ganak', 'gpmc-pin', 'ganak-pin'}, 'capture solver inputs')
        if capture['details']['gpmc_route'] == 'local-pinned-source':
            require({'cmake', 'CMAKE_CXX_COMPILER'} <= set(tools), 'capture CMake tool inventory')
    files = list(folder.glob('*.whl' if kind == 'wheel' else '*.tar.gz'))
    require(len(files) == 1 and files[0].is_file() and not files[0].is_symlink(), 'capture package inventory')
    return dict(schema=1, status='TOOLCHAIN_CAPTURED_ONLY', component=component,
                **identity(root), binary_sha256={files[0].name: file_sha(files[0])},
                tools={**{n: sha(canonical(v)) for n, v in tools.items()}, 'producer-environment': sha(raw)})



def browser_snapshot(root, component):
    """Bind existing Browser producers, without rebuilding cached libraries."""
    if component == 'browser-core':
        tools = {name: tool(name, *args) for name, args in [('rustc', ('-vV',)), ('cargo', ('--version',)), ('wasm-bindgen', ('--version',))]}
        sysroot = Path(command('rustc', '--print', 'sysroot'))
        tools['rustc']['sysroot_executable_sha256'] = file_sha(sysroot / 'bin' / 'rustc')
        tools['cargo']['sysroot_executable_sha256'] = file_sha(sysroot / 'bin' / 'cargo')
        outputs = ['pkg/quprs_web_bg.wasm']
        inputs = {'rust/Cargo.lock': file_sha(root / 'rust/Cargo.lock')}
    elif component == 'browser-counter':
        tools = {n: tool(n, '--version') for n in ('emcc', 'em++', 'cmake', 'cc', 'c++')}
        llvm = Path(command('em-config', 'LLVM_ROOT'))
        for n in ('clang', 'wasm-ld'):
            tools[n] = tool(str(llvm / n), '--version')
        outputs = ['engines/gpmc.wasm', 'engines/phase.wasm']
        # These are exact inputs, not a claim that a cache hit was compiled by
        # the current Emscripten invocation.
        inputs = {n: file_sha(root / '.browser-prefix/lib' / n) for n in ('libgmp.a', 'libgmpxx.a', 'libmpfr.a')}
    else:
        raise ValueError('browser component')
    return dict(schema=1, status='BROWSER_PRODUCER_CAPTURED_ONLY', component=component,
                **identity(root), binary_sha256={n: file_sha(root / 'web' / n) for n in outputs},
                tools=tools, input_sha256=inputs)


def verify_browser_capture(row, component, revision, tree, binaries):
    require(set(row) == {'schema','status','component','revision','tree','binary_sha256','tools','input_sha256'}
            and type(row['schema']) is int and row['schema'] == 1 and row['status'] == 'BROWSER_PRODUCER_CAPTURED_ONLY'
            and (row['component'], row['revision'], row['tree']) == (component, revision, tree), 'browser capture identity')
    require(row['binary_sha256'] == binaries and binaries and all(re.fullmatch(r'[a-f0-9]{64}', v) for v in binaries.values()), 'browser capture binary mismatch')
    required = {'rustc','cargo','wasm-bindgen'} if component == 'browser-core' else {'emcc','em++','cmake','cc','c++','clang','wasm-ld'}
    expected_inputs = {'rust/Cargo.lock'} if component == 'browser-core' else {'libgmp.a','libgmpxx.a','libmpfr.a'}
    require(component in ('browser-core','browser-counter') and set(row['tools']) == required
            and all(v.get('version') and re.fullmatch(r'[a-f0-9]{64}', v.get('executable_sha256','')) for v in row['tools'].values()), 'browser capture tool inventory')
    require(set(row['input_sha256']) == expected_inputs and all(re.fullmatch(r'[a-f0-9]{64}', v) for v in row['input_sha256'].values()), 'browser capture input inventory')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('snapshot', 'bind', 'browser'))
    p.add_argument('--kind', choices=('wheel', 'sdist'))
    p.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--cmake-cache', type=Path)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--component')
    p.add_argument('--folder', type=Path)
    a = p.parse_args()
    if a.command == 'browser':
        write(a.output, browser_snapshot(a.root, a.component))
    elif a.command == 'snapshot':
        row = snapshot(a.root, a.kind, a.cmake_cache)
        if a.kind == 'wheel' and row['details']['gpmc_route'] == 'upstream-release' and row['details']['system'] == 'Darwin':
            from release_solver_chain import original_gpmc_archive, ARCHIVE
            with (a.output.parent/ARCHIVE).open('xb') as stream:
                stream.write(original_gpmc_archive(a.root, row))
        write(a.output, row)
    else:
        write(a.output, bind(a.snapshot.read_bytes(), a.root, a.kind, a.component, a.folder))


if __name__ == '__main__':
    main()
