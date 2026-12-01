'use strict';
const {selectEvidence}=require('./codspeed-attempt-evidence.cjs');
function evidenceTests(select) {
  const job=(name,id,conclusion="success")=>({name,id,run_id:42,status:"completed",conclusion,started_at:"2026-01-01T00:00:00Z",completed_at:"2026-01-01T00:10:00Z"});
  const artifact=(logical,attempt,id)=>({name:logical+"-attempt-"+attempt,id,digest:"sha256:"+"a".repeat(64),expired:false,created_at:"2026-01-01T00:05:00Z",workflow_run:{id:42}});
  const fixture=()=>({runId:42,attempt:2,sha:"b".repeat(40),required:[["shard-a","A"],["shard-b","B"]],attempts:[{attempt:1,jobs:[job("A",1),job("B",2,"failure")]},{attempt:2,jobs:[job("B",3)]}],artifacts:[artifact("shard-a",1,10),artifact("shard-b",1,11),artifact("shard-b",2,12)]});
  let count=0;
  const good=select(fixture());
  if(good.selected.map(x=>x.id).join(",")!=="10,12") throw Error("incorrect mixed-attempt selection");count++;
  const negative=(change)=>{const f=fixture();change(f);let failed=false;try{select(f)}catch(e){failed=String(e).includes("EVIDENCE_INCOMPLETE")}if(!failed)throw Error("accepted invalid evidence");count++};
  negative(f=>f.attempts[1].jobs[0].conclusion="failure");
  negative(f=>f.artifacts.pop());
  negative(f=>f.artifacts.push({...f.artifacts[2],id:99}));
  negative(f=>f.artifacts[2].expired=true);
  negative(f=>f.artifacts[2].digest="unknown");
  negative(f=>f.artifacts[2].workflow_run.id=43);
  negative(f=>f.artifacts[2].created_at="2026-01-01T01:00:00Z");
  negative(f=>f.attempts[1].jobs.push(job("B",4)));
  negative(f=>f.attempts[1].jobs[0].run_id=43);
  negative(f=>f.attempts.pop());
  negative(f=>f.artifacts[2].id=10);
  negative(f=>f.required.push(["shard-a","A"]));
  return count;
}
console.log('CODSPEED_ATTEMPT_SELECTION_PASS',evidenceTests(selectEvidence));
