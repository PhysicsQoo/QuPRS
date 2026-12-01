'use strict';

function selectEvidence({runId,attempt,sha,required,attempts,artifacts}) {
  const fail = message => { throw Error("EVIDENCE_INCOMPLETE: "+message); };
  if (!Number.isSafeInteger(runId) || runId<=0 || !Number.isSafeInteger(attempt) || attempt<=0 || !/^[a-f0-9]{40}$/.test(sha)) fail("run/source identity");
  if (attempts.length!==attempt || attempts.some((a,i)=>a.attempt!==i+1 || !Array.isArray(a.jobs))) fail("incomplete attempt inventory");
  const selected=[], ids=new Set(), names=new Set();
  for(const [logical,jobName] of required) {
    if (!/^[a-z0-9-]+$/.test(logical) || names.has(logical)) fail("duplicate or invalid logical identity");
    names.add(logical);
    let producer;
    for(const a of attempts) {
      const matches=a.jobs.filter(j=>j.name===jobName);
      if(matches.length>1) fail("ambiguous job "+jobName);
      if(matches.length===1) producer={attempt:a.attempt,job:matches[0]};
    }
    if(!producer || producer.job.run_id!==runId || !Number.isSafeInteger(producer.job.id) || producer.job.status!=="completed" || producer.job.conclusion!=="success") fail("latest producer not successful: "+jobName);
    const name=logical+"-attempt-"+producer.attempt;
    const matches=artifacts.filter(a=>a.name===name);
    if(matches.length!==1) fail("missing or ambiguous artifact: "+name);
    const a=matches[0], j=producer.job;
    const created=Date.parse(a.created_at), start=Date.parse(j.started_at), end=Date.parse(j.completed_at);
    if(a.expired!==false || !Number.isSafeInteger(a.id) || ids.has(a.id) || !/^sha256:[a-f0-9]{64}$/.test(a.digest || "") || !Number.isFinite(created) || !Number.isFinite(start) || !Number.isFinite(end) || created<start || created>end || (a.workflow_run && a.workflow_run.id!==runId)) fail("untrusted artifact: "+name);
    ids.add(a.id);
    selected.push({logical,name,id:a.id,digest:a.digest,producer_job_id:j.id,producer_attempt:producer.attempt,producer_job_name:jobName});
  }
  if(!selected.length) fail("empty required evidence");
  return {schema:"quprs-codspeed-attempt-selection-v1",run_id:runId,aggregation_attempt:attempt,sha,selected};
}

module.exports = {selectEvidence};
