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
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT, timeout=30).strip()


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
            values = {}
            for line in cmake_cache.read_text(errors='strict').splitlines():
                match = re.match(r'(CMAKE_(?:C|CXX)_COMPILER):(?:FILEPATH|STRING)=(.+)$', line)
                if match:
                    values[match[1]] = match[2]
            require(set(values) == {'CMAKE_C_COMPILER', 'CMAKE_CXX_COMPILER'}, 'CMake compiler identity missing')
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
            require({'cmake', 'CMAKE_C_COMPILER', 'CMAKE_CXX_COMPILER'} <= set(tools), 'capture CMake tool inventory')
    files = list(folder.glob('*.whl' if kind == 'wheel' else '*.tar.gz'))
    require(len(files) == 1 and files[0].is_file() and not files[0].is_symlink(), 'capture package inventory')
    return dict(schema=1, status='TOOLCHAIN_CAPTURED_ONLY', component=component,
                **identity(root), binary_sha256={files[0].name: file_sha(files[0])},
                tools={**{n: sha(canonical(v)) for n, v in tools.items()}, 'producer-environment': sha(raw)})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('snapshot', 'bind'))
    p.add_argument('--kind', choices=('wheel', 'sdist'), required=True)
    p.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--cmake-cache', type=Path)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--component')
    p.add_argument('--folder', type=Path)
    a = p.parse_args()
    if a.command == 'snapshot':
        write(a.output, snapshot(a.root, a.kind, a.cmake_cache))
    else:
        write(a.output, bind(a.snapshot.read_bytes(), a.root, a.kind, a.component, a.folder))


if __name__ == '__main__':
    main()
