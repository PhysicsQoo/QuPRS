'use strict';
const assert=require('node:assert/strict');
const {decideNativeMatrixReuse: decide,expectedSlots}=require('./native-matrix-reuse-admission.cjs');
const hex=(digit, n)=>digit.repeat(n);
function fixture() {
  return expectedSlots.map(slot=>({
    schema:1, slot, complete:true, job_step_status:'success',
    source:{tree:hex('a',40),submodule_sha256:hex('b',64),
      contract_sha256:hex('c',64),command_contract:'native-16-python-4-rust-source-v3'},
    environment:{image_os:'Ubuntu',image_version:'20261025.179',
      runner_os:'Linux',runner_arch:'X64',python:slot.slice(0,4)+'.0',
      rustc_sha256:hex('d',64),pip_sha256:hex('e',64),
      native_libs:{gmp:'6.3.0',mpfr:'4.2.1'}}
  }));
}
const p=fixture(),m=fixture();
assert.equal(decide(p,m).certified,true,'only complete exact environment may qualify for a future proof');
const mutate=(which,change)=>{const copy=structuredClone(which);change(copy);return copy;};
assert.equal(decide(p,mutate(m,q=>q[0].environment.image_version='20261101.186')).certified,false,'image drift blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].environment.pip_sha256=hex('f',64))).certified,false,'resolver drift blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].source.tree=hex('f',40))).certified,false,'different tree blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].source.submodule_sha256=hex('f',64))).certified,false,'submodule drift blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].source.contract_sha256=hex('f',64))).certified,false,'workflow definition drift blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].source.command_contract='native-12-pytest-rust-source-v1')).certified,false,'old all-Rust-slots contract cannot attest new run');
assert.equal(decide(p,mutate(m,q=>q[0].job_step_status='failure')).certified,false,'scientific test failure blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].complete=false)).certified,false,'unattested fingerprint blocks reuse');
assert.equal(decide(p,mutate(m,q=>q[0].environment.image_version='')).certified,false,'unknown runner image blocks reuse');
assert.equal(decide(p,m.slice(1)).certified,false,'partial matrix cannot qualify');
assert.equal(decide(p.filter(r=>!r.slot.startsWith('3.14|')),m).certified,false,'legacy 12-slot matrix cannot qualify');
assert.equal(decide(p,mutate(m,q=>q[0].source.command_contract='native-12-python-4-rust-source-v2')).certified,false,'legacy contract cannot qualify');
assert.equal(decide(p,mutate(m,q=>q[0].slot=q[1].slot)).certified,false,'duplicate slot blocks reuse');
assert.equal(decide(p,[]).certified,false);
process.stdout.write('native-matrix-reuse: 16-slot positive and 14 fail-closed contracts passed\n');


// Phase ownership contract: avoid a second 16-slot allocation on every dev PR.
// Explicit label/manual remains possible and uses the complete original matrix.
// This is not a claim that different runner images or dependency sets match.
const fs = require('node:fs');
const pr = fs.readFileSync('.github/workflows/native-cross-platform-pr.yml','utf8');
const push = fs.readFileSync('.github/workflows/pytest.yml','utf8');
const dev = fs.readFileSync('.github/workflows/dev-fast.yml','utf8');
const release = fs.readFileSync('.github/workflows/release-ready-main.yml','utf8');
assert.match(pr, /types: \[opened, synchronize, reopened, ready_for_review, labeled, unlabeled\]/);
assert.match(pr, /ci-impact:\n    if: \$\{\{ github\.event_name == 'workflow_dispatch' \|\| contains\(github\.event\.pull_request\.labels\.\*\.name, 'ci-full-native'\) \}\}/);
assert.match(pr, /run_heavy: \$\{\{ steps\.resolve\.outputs\.run_heavy \}\}/);
assert.doesNotMatch(pr, /- id: request/);
assert.match(dev, /run: node \.github\/scripts\/test-native-matrix-reuse-admission\.cjs/);
assert.match(dev, /cargo update --workspace --manifest-path rust\/Cargo\.toml/);
assert.match(dev, /git diff --exit-code -- rust\/Cargo\.lock/);
assert.match(dev, /cargo update --workspace --manifest-path "\$RUNNER_TEMP\/quprs-parity\/Cargo\.toml"/);
assert.match(dev, /cmp rust\/quprs\/Cargo\.lock "\$RUNNER_TEMP\/quprs-parity\/Cargo\.lock"/);
assert.match(dev, /cargo update --workspace --manifest-path benchmarks\/rust_core\/Cargo\.toml/);
assert.match(dev, /git diff --exit-code -- benchmarks\/rust_core\/Cargo\.lock/);
assert.match(dev, /git diff --quiet "\$BASE_SHA" HEAD -- [^\n]*benchmarks\/rust_core\/Cargo\.toml benchmarks\/rust_core\/Cargo\.lock/);
const codspeed=fs.readFileSync('.github/workflows/codspeed.yml','utf8');
assert.equal((codspeed.match(/cargo metadata --locked --format-version 1 --filter-platform/g)||[]).length,2);
assert.equal((codspeed.match(/cargo codspeed build\n\s+git diff --exit-code -- Cargo\.lock/g)||[]).length,2);

assert.match(dev, /git diff --quiet "\$BASE_SHA" HEAD -- rust\/Cargo\.toml rust\/Cargo\.lock rust\/quprs\/Cargo\.toml rust\/quprs\/Cargo\.lock/);
assert.ok(!fs.existsSync('.github/workflows/release-lockfile-parity.yml'), 'standalone lockfile runner must be retired');
assert.match(pr, /native-source-matrix:\n    needs: \[ci-impact\]\n    if: \$\{\{ needs\.ci-impact\.outputs\.run_heavy == 'true' \}\}/);
assert.match(pr, /uses: \.\/\.github\/workflows\/pytest\.yml\n    with:\n      require_full_matrix: true/);
assert.match(push, /push:\n    branches: \[dev\]\n/);
assert.match(push, /python-version: \["3\.11", "3\.12", "3\.13", "3\.14"\]/);
assert.match(push, /os: \[ubuntu-latest, ubuntu-24\.04-arm, macos-15-intel, macos-15\]/);
assert.match(dev, /pull_request:\n    branches: \[dev\]/);
assert.match(dev, /python -m pytest -n auto -q -ra/);
assert.match(release, /source-correctness:\n    name: Source correctness\n    uses: \.\/\.github\/workflows\/pytest\.yml/);
assert.match(release, /\['Source correctness \/ build \(', 16\]/);
process.stdout.write('native-matrix phase ownership: explicit PR, full integration and release contracts passed\n');
