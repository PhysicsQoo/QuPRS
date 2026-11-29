const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('web/case-io.js','utf8').replaceAll('export ','');
const context={TextEncoder};vm.runInNewContext(source+'\nglobalThis.api={normalizeRequest,normalizeWorkerRequest,exportCase,importCase};',context);
const {normalizeRequest,normalizeWorkerRequest,exportCase,importCase}=context.api;
const req={circuit1:'OPENQASM 2.0;',circuit2:'OPENQASM 2.0;',mode:'wmc',strategy:'difference',distance_tolerance:1e-8,rr_tolerance:1e-10};
assert.equal(normalizeRequest(req).solver,'gpmc');
const minimal={circuit1:req.circuit1,circuit2:req.circuit2};
const defaults=normalizeWorkerRequest(minimal);
assert.equal(defaults.mode,'hybrid');assert.equal(defaults.strategy,'difference');
assert.equal(defaults.distance_tolerance,1e-8);assert.equal(defaults.rr_tolerance,1e-10);assert.equal(defaults.solver,'gpmc');
assert.equal(normalizeWorkerRequest({...minimal,mode:'wmc',solver:'rawmocs'}).solver,'rawmocs');
for(const [key,value] of [['mode',null],['strategy','wrong'],['distance_tolerance',null],['rr_tolerance',-1],['solver',null]])
 assert.throws(()=>normalizeWorkerRequest({...minimal,[key]:value}));
assert.throws(()=>importCase(JSON.stringify({format:'quprs-browser-case',schema:1,request:minimal})));
assert.equal(importCase(JSON.stringify(exportCase({...req,solver:'rawmocs'}))).request.solver,'rawmocs');
assert.equal(importCase(JSON.stringify({request:req,status:'forged'})).request.solver,'gpmc');
for(const solver of [null,'ganak','unknown',0])assert.throws(()=>normalizeRequest({...req,solver}));
const code=fs.readFileSync('web/worker.js','utf8').replace(/^import .*;$/gm,'').replaceAll('import.meta.url',"'https://example.com/worker.js'");
async function run(request,reply,immediate=false,missing=false){
 const sent=[],calls=[];let freed=false;
 class BrowserJob{
   job(){return JSON.stringify(immediate?{report:{status:'unknown',solver_invoked:false}}:{engine:'gpmc',cnf:'p cnf 1 0'});}
   finish(stdout){calls.push(['gpmc',stdout]);return JSON.stringify({report:{solver_invoked:true}});}
   free(){freed=true;}
 }
 if(!missing)BrowserJob.prototype.finish_rawmocs=function(...args){calls.push(['rawmocs',...args]);return JSON.stringify({report:{solver_invoked:true,actual_solver:'rawmocs',solver_version:'0.5.0'}})};
 const self={postMessage(message){sent.push(message);if(message.count_request)queueMicrotask(()=>self.onmessage({data:{count_result:reply}}))}};
 vm.runInNewContext(code,{self,BrowserJob,init:async()=>{},normalizeWorkerRequest,URL});
 await self.onmessage({data:{request}});assert(freed||sent.at(-1).error);
 return {sent,calls,last:sent.at(-1)};
}
(async()=>{
 let r=await run(minimal,{id:1,engine:'gpmc',stdout:'ok'});
 assert.equal(r.sent[0].count_request.engine,'gpmc');assert.equal(r.last.report.actual_solver,'gpmc');
 r=await run({...req,solver:'rawmocs'},{id:1,engine:'rawmocs',status:0,stdout:'count',stderr:'receipt',ack:'ack'});
 assert.equal(r.sent[0].count_request.engine,'rawmocs');assert.equal(r.calls[0][0],'rawmocs');assert.equal(r.last.report.actual_solver,'rawmocs');
 r=await run({...req,solver:'rawmocs',mode:'reduction'},null,true);
 assert.equal(r.sent.length,1);assert.equal(r.last.report.actual_solver,null);assert.equal(r.last.report.requested_solver,'rawmocs');
 for(const reply of [{id:2,engine:'rawmocs'},{id:1,engine:'gpmc'},{id:1,engine:'rawmocs',error:'failure'}]){
  r=await run({...req,solver:'rawmocs'},reply);assert(r.last.error);assert.equal(r.calls.length,0);
 }
 r=await run({...req,solver:'rawmocs'},null,false,true);assert(r.last.error);assert.equal(r.sent.length,1);
 console.log('W3_REQUEST_CASE_REPLAY_CONTRACT_PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
