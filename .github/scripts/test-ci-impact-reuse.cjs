'use strict';
const assert = require('node:assert/strict');
const resolve = require('./ci-impact-reuse.cjs');

const sha = 'a'.repeat(40);
const previous = 'b'.repeat(40);
const base = 'c'.repeat(40);
const before = (overrides = {}) => ({
  id: 99, conclusion: 'success', status: 'completed', head_sha: previous,
  pull_requests: [{
    number: 131,
    head: {repo: {id: 11}},
    base: {sha: base, ref: 'dev'}
  }],
  ...overrides
});

async function execute({files = [{filename: 'docs/development/notes.md'}], prior = before(),
  jobs = [{name: 'Named Bench', status: 'completed', conclusion: 'success'}],
  action = 'synchronize', eventName = 'pull_request', compareStatus = 'ahead',
  compareBehind = 0, throwAPI = false, failSource = false,
  sources = {before: '/// Before\npub fn run() {}\n',
             after: '/// After\npub fn run() {}\n'},
  workflowFile = 'codspeed.yml',
  requiredJobs = [{name: 'Named Bench', count: 1}]} = {}) {
  const outputs = {};
  const context = {
    repo: {owner: 'PhysicsQoo', repo: 'QuPRS'}, runId: 1000,
    eventName, payload: {action,
      pull_request: {number: 131, head: {sha, ref: 'feat/per-call-tolerance-api',
        repo: {full_name: 'PhysicsQoo/QuPRS', id: 11}},
      base: {sha: base, ref: 'dev'}}
    }
  };
  const core = {
    setOutput: (k,v) => {outputs[k] = v;}, info: () => {}, warning: () => {},
    summary: {addRaw() {return this;}, async write() {}}
  };
  const github = {
    rest: {
      actions: {
        async listWorkflowRuns() {
          if (throwAPI) throw new Error('unavailable');
          return {data: {workflow_runs: [prior]}};
        },
        listJobsForWorkflowRun: () => {}
      },
      repos: {
        async compareCommits() {
          return {data: {status: compareStatus, behind_by: compareBehind,
            files: files.map(f => ({status: 'modified', ...f}))}};
        },
        async getContent({ref}) {
          if (failSource) throw new Error('source unavailable');
          const content = ref === previous ? sources.before : sources.after;
          return {data: {type: 'file', encoding: 'base64',
            size: content.length, content: Buffer.from(content).toString('base64')}};
        }
      }
    },
    async paginate() {return jobs;}
  };
  const result = await resolve({
    github,context,core, workflowFile, requiredJobs
  });
  assert.equal(outputs.run_heavy, String(result.runHeavy));
  return result.runHeavy;
}

(async () => {
  assert.equal(await execute(), false, 'docs-only can reuse prior success');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs', status: 'modified'}]}), false, 'only Rustdoc may reuse successful previous measurement');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs', status: 'modified'}],
    sources: {before: '/// Before\npub fn run() {}\n',
              after: '/// After\npub fn run() { println!("change"); }\n'}}), true, 'Rust code changes force measurement');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs', status: 'modified'}],
    sources: {before: 'const S:&str=r#"\n/// Before\n"#;\n',
              after: 'const S:&str=r#"\n/// After\n"#;\n'}}), true, 'raw string changes force measurement');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs', status: 'modified'}], failSource:true}), true, 'missing full source fails closed');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs', status: 'renamed', previous_filename:'rust/quprs/src/circuit.rs'}]}), true, 'rename fails closed');
  assert.equal(await execute({files: [{filename: '.github/workflows/codspeed.yml',status:'modified'}]}), true, 'own workflow changes force measurement');
  assert.equal(await execute({files: [{filename: '.github/scripts/codspeed-pr-impact.cjs',status:'modified'}]}), true, 'routing changes invalidate evidence');
  assert.equal(await execute({files: [{filename: 'rust/quprs/src/lib.rs',status:'modified'}],
    prior:before({conclusion:'failure'})}), true, 'failed prior Rustdoc evidence is not reusable');
  assert.equal(await execute({files: [{filename: 'src/QuPRS/core.py'}]}), true, 'code must run');
  assert.equal(await execute({files: [{filename: 'benchmarks/codspeed/suite_catalog.json'}]}), true, 'registry must run');
  assert.equal(await execute({prior: before({conclusion: 'failure'})}), true, 'failed run cannot reuse');
  assert.equal(await execute({prior: before({pull_requests: [{number: 131, head: {repo: {id: 11}}, base: {sha: 'd'.repeat(40), ref:'dev'}}]})}), true, 'base mismatch');
  assert.equal(await execute({jobs: [{name:'Named Bench', conclusion:'skipped', status:'completed'}]}), true, 'skipped job is not successful evidence');
  assert.equal(await execute({files: Array.from({length: 300}, (_,i) => ({filename:`docs/${i}.md`}))}), true, 'truncated diff fails closed');
  assert.equal(await execute({compareStatus:'diverged', compareBehind:1}), true, 'force/rebase cannot reuse');
  assert.equal(await execute({throwAPI:true}), true, 'API outage fails closed');
  assert.equal(await execute({eventName:'push'}), true, 'push unchanged policy');
  assert.equal(await execute({action:'opened'}), true, 'first PR opens require fresh evidence');
  assert.equal(await execute({files: [], prior: before({head_sha:sha}), action:'edited'}), false, 'non-code edited event can reuse exact successful SHA');
  assert.equal(await execute({files: [{filename: '.github/workflows/wmc-conservative-policy.yml'}]}), false, 'manual WMC workflow does not force CodSpeed');
  assert.equal(await execute({workflowFile: 'native-cross-platform-pr.yml', files: [{filename: '.github/workflows/pytest.yml'}]}), true, 'called pytest workflow invalidates native evidence');
  // A green lightweight admission job is not proof that the expensive
  // official asset, native and installed-wheel gates ever ran.
  const fullSteps = [
    'Offline unified pin and update contracts',
    'Verify current official assets (PR or explicit full revalidation)',
    'Native registry dependency and scoped tests',
    'Python API and public Rust FFI admission (official source distribution)'
  ];
  const admissionJob = {name:'admission', status:'completed', conclusion:'success',
    steps:fullSteps.map(name=>({name,status:'completed',conclusion:'success'}))};
  const admission = (overrides={}) => execute({
    workflowFile:'rawmocs-version.yml',
    requiredJobs:[{name:'admission',count:1,requiredSteps:fullSteps}],
    jobs:[admissionJob],
    files:[{filename:'.github/workflows/hosted-solver-comparison.yml'}],
    ...overrides
  });
  assert.equal(await admission(),false,'fully measured same-base admission can be reused');
  assert.equal(await admission({files:[{filename:'scripts/test_release_ready_policy.js'}]}),false,'independent release-policy test does not rebuild admission');
  for (const file of ['README.md','pyproject.toml','rust/quprs/src/wmc.rs',
    'rust/python_ffi/src/lib.rs','scripts/install_gpmc_release.py','scripts/web/rawmocs-release.json',
    '.github/scripts/ci-impact-reuse.cjs','.github/workflows/rawmocs-version.yml']) {
    assert.equal(await admission({files:[{filename:file}]}),true,'changed admission dependency '+file);
  }
  for(const conclusion of ['skipped','failure','cancelled']) {
    assert.equal(await admission({jobs:[{...admissionJob,steps:admissionJob.steps.map((step,i)=>i===3?{...step,conclusion}:step)}]}),true,'partial or reused admission cannot be a full witness');
  }
  assert.equal(await admission({jobs:[{...admissionJob,steps:undefined}]}),true,'missing step evidence forces fresh admission');
  assert.equal(await admission({jobs:[{...admissionJob,steps:admissionJob.steps.slice(0,3)}]}),true,'missing required step forces fresh admission');
  assert.equal(await admission({jobs:[{...admissionJob,steps:[...admissionJob.steps,admissionJob.steps[0]]}]}),true,'ambiguous step evidence forces fresh admission');
  assert.equal(await admission({throwAPI:true}),true,'API outage forces full admission');
  assert.equal(await admission({eventName:'workflow_dispatch'}),true,'manual path never reuses PR evidence');
  const {expectedSlots} = require('./native-matrix-reuse-admission.cjs');
  const names = expectedSlots.map(slot => {
    const [py, os] = slot.split('|');
    return `Native source correctness matrix / build (${py}, ${os})`;
  });
  const required = [...names.map(name => ({name,count:1})),
    {prefix:'Native source correctness matrix / build (', count:names.length}];
  const fullJobs = names.map(name => ({name,status:'completed',conclusion:'success'}));
  const reuse = jobs => execute({workflowFile:'native-cross-platform-pr.yml',requiredJobs:required,jobs});
  assert.equal(names.length,16);
  assert.equal(await reuse(fullJobs),false,'all exact 16 slots may reuse same-base evidence');
  assert.equal(await reuse(fullJobs.slice(0,12)),true,'legacy 12 slots cannot reuse');
  assert.equal(await reuse([...fullJobs.slice(0,15),fullJobs[0]]),true,'duplicate slot cannot reuse');
  assert.equal(await reuse([...fullJobs,{...fullJobs[0],name:'Native source correctness matrix / build (unknown)'}]),true,'unexpected slot cannot reuse');
  assert.equal(await reuse(fullJobs.map((job,i)=>i===0?{...job,conclusion:'skipped'}:job)),true,'skipped slot cannot reuse');
  process.stdout.write('ci-impact-reuse: exact sixteen-slot and fail-closed contracts passed\\n');
})().catch(error => { console.error(error); process.exitCode = 1; });


// One current owner of the shared PR reuse fixture. Actual per-lane routing
// and lane-specific fail-closed controls still execute in their own jobs.
{
  const fs=require('node:fs');
  const root='.github/workflows/';
  const owners=fs.readdirSync(root).filter(name=>name.endsWith('.yml') &&
    fs.readFileSync(root+name,'utf8').split('\n').some(line=>/^\s*(?:run:\s*)?node \.github\/scripts\/test-ci-impact-reuse\.cjs\s*$/.test(line)));
  assert.deepEqual(owners,['dev-fast.yml']);
  for (const name of ['wmc-conservative-policy.yml','solver-cross-backend-conformance.yml']) {
    const workflow=fs.readFileSync(root+name,'utf8');
    assert.match(workflow,/^on:\n  workflow_dispatch:\n\npermissions:/m);
    assert.doesNotMatch(workflow,/^  ci-impact:|^    needs: \[ci-impact\]/m);
  }
}
