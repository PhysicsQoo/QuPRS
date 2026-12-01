'use strict';
// Latest execution of each required producer, not latest artifact by name.
const fail = reason => { throw new Error('EVIDENCE_INCOMPLETE: ' + reason); };
const id = value => Number.isSafeInteger(value) && value > 0;
function inventory({fairness=false,solverCPU=false,memory=false,crossMethod=false,pythonCore=false,walltime=false}={}) {
  if (fairness && solverCPU) fail('conflicting solver scopes');
  const result=Array.from({length:5},(_,i)=>['quprs-sha-simulation-'+i,'Run benchmarks (3.12, '+i+', 5)']);
  result.push(['quprs-sha-walltime-handoff','Run benchmarks (3.12, 0, 5)'],
    ['quprs-sha-rust-core-simulation','Same SHA native Rust CPU'],
    ['quprs-sha-rawmocs-cpu-rust','Same SHA RaWMoCS / GPMC CPU (rust)']);
  if (fairness) for (const c of ['python-fair','rust-api'])
    result.push(['quprs-sha-rawmocs-cpu-'+c,'Same SHA RaWMoCS / GPMC CPU ('+c+')']);
  if (solverCPU) result.push(['quprs-sha-rawmocs-cpu-python','Same SHA RaWMoCS / GPMC CPU (python)'],
    ['quprs-sha-solver-cpu','Same SHA Solver subprocess CPU (manual)']);
  if (memory) result.push(['quprs-sha-rust-core-memory','Same SHA native Rust Memory (manual)']);
  if (pythonCore) result.push(['quprs-sha-python-core','SAME-SHA Python native-code CPU (opt-in)']);
  if (walltime) result.push(['paired-codspeed-walltime-provenance','Paired Solver-inclusive CodSpeed WallTime','walltime-report']);
  if (crossMethod) {
    if (!walltime) fail('cross-method requires explicit base');
    for (const m of ['simulation','walltime'])
      result.push(['quprs-sha-cross-method-'+m,'Same SHA expanded cross-method '+m+' (manual)']);
  }
  return result;
}
function resolve({run,jobs,artifacts,runId,attempt,sha,repositoryId,headRepositoryId,flags}) {
  if (![runId,attempt,repositoryId,headRepositoryId].every(id)||! /^[a-f0-9]{40}$/.test(sha)||
      run.id!==runId||run.run_attempt!==attempt||run.head_sha!==sha||
      run.path!=='.github/workflows/codspeed.yml'||run.repository?.id!==repositoryId||
      run.head_repository?.id!==headRepositoryId) fail('wrong workflow/run/source identity');
  const selected=[],usedIds=new Set();
  for (const [logical,name,destination=logical] of inventory(flags)) {
    const matches=jobs.filter(j=>j.name===name);
    if (!matches.length||matches.some(j=>!id(j.id)||!id(j.run_attempt)||j.run_attempt>attempt||
        j.run_id!==runId||j.head_sha!==sha)) fail('missing or invalid producer: '+name);
    const latest=Math.max(...matches.map(j=>j.run_attempt));
    const candidates=matches.filter(j=>j.run_attempt===latest);
    if (candidates.length!==1||candidates[0].status!=='completed'||candidates[0].conclusion!=='success')
      fail('latest producer not uniquely successful: '+name);
    const job=candidates[0],artifactName=logical+'-run-'+runId+'-attempt-'+latest;
    const hits=artifacts.filter(a=>a.name===artifactName);
    if (hits.length!==1) fail('missing or duplicate artifact: '+artifactName);
    const a=hits[0],source=a.workflow_run;
    const created=Date.parse(a.created_at),started=Date.parse(job.started_at),completed=Date.parse(job.completed_at);
    if (!id(a.id)||usedIds.has(a.id)||a.expired!==false||
        !/^sha256:[a-f0-9]{64}$/.test(a.digest||'')||source?.id!==runId||
        source.repository_id!==repositoryId||source.head_repository_id!==headRepositoryId||
        source.head_sha!==sha||![created,started,completed].every(Number.isFinite)||
        created<started||created>completed) fail('invalid or foreign artifact: '+artifactName);
    usedIds.add(a.id);
    selected.push({logical,destination,name:artifactName,artifact_id:a.id,digest:a.digest,
      job_name:name,job_id:job.id,producer_attempt:latest});
  }
  return {schema:'quprs-codspeed-attempt-selection-v1',status:'PRODUCER_METADATA_SELECTED',
    run_id:runId,consumer_attempt:attempt,head_sha:sha,artifacts:selected};
}
module.exports={inventory,resolve};
