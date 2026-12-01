import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from capture_release_toolchain import bind, canonical, sha, write, verify_browser_capture, command, cmake_compilers


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ctx = {'revision': 'a'*40, 'tree': 'b'*40}
        self.row = dict(schema=1, status='PRODUCER_ENVIRONMENT_CAPTURED_ONLY', kind='sdist', **self.ctx,
                        tools={n: {'version': 'v1'} for n in ('python', 'maturin', 'build')}, details={}, input_sha256={})
        (self.root/'quprs-0.18.2.tar.gz').write_bytes(b'package')

    def check(self, component='sdist'):
        with patch('capture_release_toolchain.identity', return_value=self.ctx):
            return bind(canonical(self.row), self.root, 'sdist', component, self.root)

    def test_binding(self):
        row = self.check()
        self.assertEqual(row['binary_sha256'], {'quprs-0.18.2.tar.gz': sha(b'package')})
        self.assertEqual(row['tools']['producer-environment'], sha(canonical(self.row)))

    def test_checkout_mismatch(self):
        self.row['tree'] = 'c'*40
        with self.assertRaisesRegex(ValueError, 'checkout identity'): self.check()

    def test_missing_tool(self):
        del self.row['tools']['maturin']
        with self.assertRaisesRegex(ValueError, 'tool inventory'): self.check()

    def test_extra_package(self):
        (self.root/'extra.tar.gz').write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'package inventory'): self.check()

    def test_wrong_component(self):
        with self.assertRaisesRegex(ValueError, 'capture component'): self.check('wheel-ubuntu-latest')

    def test_wheel_target_and_compilers(self):
        self.row['kind']='wheel'
        self.row['tools'].update({n: {'version':'v1'} for n in ('rustc','cargo','cc','ar','pkg-config','cmake','CMAKE_CXX_COMPILER')})
        self.row['details']={'target':'x86_64-unknown-linux-gnu','gpmc_route':'local-pinned-source'}
        self.row['input_sha256']={n:sha(n.encode()) for n in ('gpmc','ganak','gpmc-pin','ganak-pin')}
        (self.root/'quprs-0.18.2.whl').write_bytes(b'wheel')
        with patch('capture_release_toolchain.identity', return_value=self.ctx):
            def check(component): return bind(canonical(self.row),self.root,'wheel',component,self.root)
            self.assertEqual(check('wheel-ubuntu-latest')['binary_sha256'],{'quprs-0.18.2.whl':sha(b'wheel')})
            with self.assertRaisesRegex(ValueError,'target mismatch'): check('wheel-macos-15')
            del self.row['tools']['CMAKE_CXX_COMPILER']
            with self.assertRaisesRegex(ValueError,'CMake tool inventory'): check('wheel-ubuntu-latest')

    def test_browser_capture_matches_wasm(self):
        bins={'pkg/quprs_web_bg.wasm':sha(b'wasm')}
        row=dict(schema=1,status='BROWSER_PRODUCER_CAPTURED_ONLY',component='browser-core',**self.ctx,
                 binary_sha256=bins,tools={n:dict(version='v1',executable_sha256=sha(n.encode())) for n in ('rustc','cargo','wasm-bindgen')},
                 input_sha256={'rust/Cargo.lock':sha(b'lock')})
        def check(): return verify_browser_capture(row,'browser-core',self.ctx['revision'],self.ctx['tree'],bins)
        check()
        row['binary_sha256']={'pkg/quprs_web_bg.wasm':'0'*64}
        with self.assertRaisesRegex(ValueError,'binary mismatch'): check()
        row['binary_sha256']=bins;del row['tools']['wasm-bindgen']
        with self.assertRaisesRegex(ValueError,'tool inventory'): check()

    def test_cmake_configured_cxx_only_ignores_unused_c_hint(self):
        cache=self.root/'CMakeCache.txt'
        compiler=self.root/'c++'; compiler.touch()
        c=self.root/'cc'; c.touch()
        cache.write_text(f'CMAKE_C_COMPILER:UNINITIALIZED={c}\nCMAKE_CXX_COMPILER:STRING={compiler}\n')
        folder=self.root/'CMakeFiles/3.31.6'; folder.mkdir(parents=True)
        record=folder/'CMakeCXXCompiler.cmake'
        record.write_text(f'set(CMAKE_CXX_COMPILER "{compiler}")\n')
        self.assertEqual(cmake_compilers(cache),{'CMAKE_CXX_COMPILER':str(compiler)})
        (folder/'CMakeCCompiler.cmake').write_text(f'set(CMAKE_C_COMPILER "{c}")\n')
        self.assertEqual(cmake_compilers(cache),{'CMAKE_C_COMPILER':str(c),'CMAKE_CXX_COMPILER':str(compiler)})
        cache.write_text(f'CMAKE_C_COMPILER:STRING={c}\nCMAKE_CXX_COMPILER:STRING={c}\n')
        with self.assertRaisesRegex(ValueError,'cache mismatch'): cmake_compilers(cache)
        record.unlink()
        with self.assertRaisesRegex(ValueError,'CXX compiler identity missing'): cmake_compilers(cache)

    def test_probe_stderr_does_not_corrupt_sysroot_and_no_stale_jobserver(self):
        program = "import os,sys; assert not any(k in os.environ for k in ('CARGO_MAKEFLAGS','MAKEFLAGS','MFLAGS')); print('jobserver warning',file=sys.stderr); print('/actual/sysroot')"
        with patch.dict(os.environ, {'CARGO_MAKEFLAGS':'-j --jobserver-fds=3,5','MAKEFLAGS':'-j','MFLAGS':'-j'}):
            self.assertEqual(command(sys.executable,'-c',program),'/actual/sysroot')
            self.assertIn('CARGO_MAKEFLAGS',os.environ)

    def test_exclusive_write(self):
        path = self.root/'capture.json'; write(path, self.row)
        self.assertEqual(json.loads(path.read_bytes()), self.row)
        with self.assertRaises(FileExistsError): write(path, self.row)


if __name__ == '__main__':
    unittest.main()
