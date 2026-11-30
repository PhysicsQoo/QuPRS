'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const active=fs.readFileSync('.github/workflows/native-qasm3-contract.yml','utf8');
const optin=fs.readFileSync('.github/workflows/rust-one-qubit-matrix-oracle.yml','utf8');
const manifest=active.split('  workflow_dispatch:')[0];
for(const path of [
  'rust/quprs/src/qasm.rs','rust/quprs/src/ir.rs',
  'rust/quprs/src/rational.rs','rust/quprs/src/gates.rs',
  'src/QuPRS/interface/load_qiskit.py',
  'test/test_qasm3_python_global_phase.py','test/test_rust_qasm3_subset.py',
  'test/test_rust_qasm_fail_closed.py','test/test_rust_p_phase_semantics.py',
  'test/test_graphstate16_qiskit_provenance.py'
])assert.ok(manifest.includes("- '"+path+"'"),'missing PR trigger: '+path);
for(const test of [
  'qasm::tests','gates::tests::test_apply_p',
  'gates::tests::test_p_u1_relative_phase_unit_contract',
  'test/test_rust_qasm3_subset.py','test/test_qasm3_python_global_phase.py',
  'test/test_rust_qasm_fail_closed.py','test/test_rust_p_phase_semantics.py',
  'test/test_graphstate16_qiskit_provenance.py'
])assert.ok(active.includes(test),'lost scientific test: '+test);
assert.equal((active.match(/maturin build --release/g)||[]).length,1,'build only one pinned source wheel');
assert.equal((active.match(/actions\/download-artifact@v4/g)||[]).length,1,'reuse the built wheel');
const guardEvents=optin.split(/^permissions:/m)[0];
assert.doesNotMatch(guardEvents,/^  pull_request:|^  push:/m,'historical diagnostics manual only');
assert.match(guardEvents,/^  workflow_dispatch:/m);
assert.match(optin,/qiskit: \["1\.4\.6", "2\.6\.1"\]/);
assert.match(optin,/cargo test --locked --manifest-path rust\/Cargo\.toml -p quprs --lib --release/);
assert.match(optin,/if: matrix\.qiskit == '1\.4\.6'/);
for(const name of [
  'test_rust_u2_semantics.py','test_rust_p_phase_semantics.py',
  'test_rust_qasm_fail_closed.py','test_rust_qasm_cp_exact.py',
  'test_rust_exact_global_phase_verdict.py','test_rust_global_phase_qasm_contract.py',
  'test_issue21_register_partitions.py'
])assert.ok(optin.includes('test/'+name),'missing historical compatibility test '+name);
for(const name of ["rust-cp-two-qubit-oracle","rust-global-phase-exact","rust-global-phase-source-contract","rust-qasm-cp-exact","rust-qasm-source-guard","rust-u2-semantics"])assert.ok(!fs.existsSync('.github/workflows/'+name+'.yml'),'retired duplicate workflow still exists '+name);
process.stdout.write('native-qasm-consolidation: one resolved-wheel owner and one manual pinned-version owner OK\n');
