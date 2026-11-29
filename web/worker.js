// Browser adapter for the original QuPRS core. MIT licensed.
import init,{BrowserJob} from './pkg/quprs_web.js?v=20261129-rawmocs-w3';
import {normalizeWorkerRequest} from './case-io.js';
const ready=init({module_or_path:new URL('./pkg/quprs_web_bg.wasm?v=20261129-rawmocs-w3',import.meta.url)});
let pending=null,started=false;
self.onmessage=async({data})=>{
 if(data.count_result){
   if(!pending)return;
   const r=data.count_result,p=pending;pending=null;
   if(r.id!==p.id||r.error||r.engine!==p.engine){p.reject(new Error(r.error||'Counter response identity mismatch'));return}
   p.resolve(r);return
 }
 if(started){self.postMessage({error:'Worker accepts exactly one comparison'});return}
 started=true;
 let prepared;
 try{
  const request=normalizeWorkerRequest(data.request);
  await ready;prepared=new BrowserJob(JSON.stringify(request));const job=JSON.parse(prepared.job());
  if(job.report){
   if(job.report.solver_invoked)throw Error('Unexpected immediate counter report');
   self.postMessage({report:{...job.report,requested_solver:request.solver,actual_solver:null}});return
  }
  if(request.mode==='reduction'||job.engine!=='gpmc'||typeof job.cnf!=='string')throw Error('Unexpected prepared counter job');
  const engine=request.solver;
  if(engine==='rawmocs'&&typeof prepared.finish_rawmocs!=='function')throw Error('RaWMoCS replay adapter unavailable');
  const result=await new Promise((resolve,reject)=>{pending={id:1,engine,resolve,reject};self.postMessage({count_request:{id:1,engine,cnf:job.cnf}})});
  const finished=JSON.parse(engine==='rawmocs'
    ?prepared.finish_rawmocs(result.engine,result.status,result.stdout,result.stderr,result.ack||'')
    :prepared.finish(result.stdout));
  if(finished.error)throw Error(finished.error);
  if(!finished.report?.solver_invoked)throw Error('Counter result not consumed');
  if(engine==='rawmocs'&&(finished.report.actual_solver!=='rawmocs'||finished.report.solver_version!=='0.5.1'))throw Error('RaWMoCS replay identity mismatch');
  finished.report.requested_solver=engine;
  finished.report.actual_solver=engine;
  finished.report.engine_timing={load_ms:result.load_ms,solve_ms:result.elapsed_ms,heap_bytes:result.heap_bytes};
  self.postMessage(finished);
 }catch(e){self.postMessage({error:String(e)})}finally{prepared?.free();pending=null}
};
