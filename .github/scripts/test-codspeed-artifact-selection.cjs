'use strict';
function contracts({inventory,resolve}) {
  const sha='a'.repeat(40),runId=123,repositoryId=7,headRepositoryId=7,attempt=3;
  function fixture() {
    const flags={fairness:true,walltime:true,memory:true,crossMethod:true,pythonCore:true};
    const run={id:runId,run_attempt:attempt,head_sha:sha,path:'.github/workflows/codspeed.yml',
      repository:{id:repositoryId},head_repository:{id:headRepositoryId}};
    const jobs=[],artifacts=[];
    for(const [logical,name] of inventory(flags)){
      if(!jobs.some(j=>j.name===name)) jobs.push({id:100+jobs.length,name,run_id:runId,
        run_attempt:1,head_sha:sha,status:'completed',conclusion:'success',
        started_at:'2026-12-01T01:00:00Z',completed_at:'2026-12-01T01:01:00Z'});
      artifacts.push({id:1000+artifacts.length,name:logical+'-run-123-attempt-1',
        digest:'sha256:'+'b'.repeat(64),expired:false,created_at:'2026-12-01T01:00:30Z',
        workflow_run:{id:runId,repository_id:repositoryId,head_repository_id:headRepositoryId,head_sha:sha}});
    }
    return {run,jobs,artifacts,runId,attempt,sha,repositoryId,headRepositoryId,flags};
  }
  let passed=0;
  function check(value){if(!value)throw Error('contract assertion failed');passed++;}
  function rejects(change){
    const f=fixture();change(f);let rejected=false;
    try{resolve(f);}catch(e){rejected=String(e).includes('EVIDENCE_INCOMPLETE');}
    check(rejected);
  }
  const f=fixture(),selected=resolve(f);
  check(selected.artifacts.length===15&&selected.artifacts.every(a=>a.producer_attempt===1));
  const old=f.jobs.find(j=>j.name==='Same SHA RaWMoCS / GPMC CPU (rust)');
  f.jobs.push({...old,id:900,run_attempt:2});
  const a=f.artifacts.find(a=>a.name.startsWith('quprs-sha-rawmocs-cpu-rust-run'));
  f.artifacts.push({...a,id:9999,name:a.name.replace('attempt-1','attempt-2')});
  check(resolve(f).artifacts.find(a=>a.logical==='quprs-sha-rawmocs-cpu-rust').artifact_id===9999);
  rejects(f=>f.jobs.push({...f.jobs[0],id:999,run_attempt:2,conclusion:'failure'}));
  rejects(f=>f.jobs.push({...f.jobs[0],id:999}));
  rejects(f=>f.jobs[0].head_sha='c'.repeat(40));
  rejects(f=>f.jobs[0].run_attempt=4);
  rejects(f=>f.artifacts.pop());
  rejects(f=>f.artifacts.push({...f.artifacts[0],id:99999}));
  rejects(f=>f.artifacts[0].expired=true);
  rejects(f=>f.artifacts[0].digest='missing');
  rejects(f=>f.artifacts[0].workflow_run.head_sha='c'.repeat(40));
  rejects(f=>f.artifacts[0].workflow_run.id=124);
  rejects(f=>f.artifacts[0].workflow_run.head_repository_id=8);
  rejects(f=>f.artifacts[0].created_at='2026-12-01T02:00:00Z');
  rejects(f=>f.artifacts[1].id=f.artifacts[0].id);
  rejects(f=>f.run.path='.github/workflows/other.yml');
  rejects(f=>f.run.run_attempt=2);
  rejects(f=>f.flags.solverCPU=true);
  const extra=fixture();extra.artifacts.push({...extra.artifacts[0],id:99999,name:'unexpected'});
  check(resolve(extra).artifacts.length===15);
  check(inventory().length===8);
  check(inventory({solverCPU:true}).length===10);
  return passed;
}
module.exports=contracts;
if(require.main===module) console.log('codspeed artifact selection: '+contracts(require('./codspeed-artifact-selection.cjs'))+' contracts PASS');
