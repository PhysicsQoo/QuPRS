// MIT licensed worker ownership / cancellation boundary for PathsumWMC.
// The page owns every worker, so Stop/timeout explicitly terminates the solver
// and its counter workers. No reliance on nested-worker lifetime propagation.
export const runtimeVersion='20261115-quprs-source-mpfr-v2';
export function createWorkerHost(root,engineRoot,timeoutMs=200000,options={}) {
  const WorkerCtor=options.WorkerCtor||Worker;
  const children=new Set();let settled=false,resolve,reject;
  const result=new Promise((a,b)=>{resolve=a;reject=b});
  const failure=(message,code='ERROR')=>Object.assign(new Error(message),{code});
  const finish=(data,error)=>{
    if(settled)return;settled=true;clearTimeout(timer);
    root.terminate();for(const child of children)child.terminate();children.clear();
    error?reject(error):resolve(data);
  };
  const timer=setTimeout(()=>finish(null,failure(`Time limit reached (${timeoutMs/1000} seconds).`,'TIMEOUT')),timeoutMs);
  root.onerror=e=>{e.preventDefault?.();finish(null,failure(e.message))};
  root.onmessage=({data})=>{
    if(settled)return;
    if(data.count_request) {
      const job=data.count_request;
      if(job.engine==='rawmocs'){
        // Explicit two-stage route. All children remain owned by this host.
        // No fallback; errors never become numerical count responses.
        let child;
        const started=Date.now();
        const retire=()=>{if(child&&children.delete(child))child.terminate();child=undefined};
        const reply=response=>{retire();if(!settled)root.postMessage({count_result:{...response,id:job.id,engine:'rawmocs'}})};
        const fail=message=>reply({error:String(message)});
        const launch=(path,onMessage)=>{
          const url=new URL(path,engineRoot);url.searchParams.set('v',runtimeVersion);
          const current=new WorkerCtor(url);child=current;children.add(current);
          current.onerror=e=>{e.preventDefault?.();if(child===current&&!settled)fail(e.message)};
          current.onmessage=({data})=>{if(child!==current||settled)return;
            try{if(data?.id!==job.id)throw Error('Unexpected counter response id');onMessage(data,current)}
            catch(e){fail(e)}
          };
          return current;
        };
        try{
          if(!Number.isSafeInteger(job.id)||typeof job.cnf!=='string')throw Error('Invalid RaWMoCS request');
          const expected=job.cnf.split(/\r?\n/).filter(l=>l.startsWith('c p quprs-phase ')).length;
          launch('phase-worker.js',data=>{
            if(data.type!=='materialized'||typeof data.cnf!=='string')throw Error(data.message||'Phase materialization failed');
            const ack=expected?`c o quprs-phase-weights ${expected}`:'';
            if((data.ack??'')!==ack||data.cnf.split(/\r?\n/).some(l=>l.startsWith('c p quprs-phase ')))throw Error('Invalid phase acknowledgement');
            const cnf=data.cnf;retire();
            let ready=false,loaded;
            const counter=launch('rawmocs-v0.5.0/worker.js',(message,current)=>{
              if(message.type==='ready'&&!ready){ready=true;loaded=Date.now();current.postMessage({type:'solve',id:job.id});return}
              if(!ready||message.type!=='count'||message.status!==0||typeof message.stdout!=='string'||typeof message.stderr!=='string')throw Error(message.message||message.stderr||'RaWMoCS counter failed');
              reply({status:message.status,stdout:message.stdout,stderr:message.stderr,ack,
                load_ms:loaded-started,elapsed_ms:Date.now()-loaded,heap_bytes:null});
            });
            counter.postMessage({type:'prepare',id:job.id,cnf,digits:30,mode:'auto',
              timeout:Math.max(1,Math.min(200000,Math.floor(timeoutMs-(Date.now()-started))))});
          }).postMessage({id:job.id,cnf:job.cnf});
        }catch(e){fail(e)}
        return;
      }
      let child;
      try {
        const url=new URL('runner.js',engineRoot);url.searchParams.set('v',runtimeVersion);
        child=new WorkerCtor(url);children.add(child);
        const reply=response=>{
          if(!children.delete(child))return;child.terminate();
          if(!settled)root.postMessage({count_result:{id:job.id,...response}});
        };
        child.onerror=e=>{e.preventDefault?.();reply({error:e.message})};
        child.onmessage=({data:response})=>{if(!response.progress)reply(response)};
        child.postMessage({engine:job.engine,cnf:job.cnf});
      } catch(e) {
        if(child){children.delete(child);child.terminate()}
        root.postMessage({count_result:{id:job.id,error:String(e)}});
      }
      return;
    }
    if(data.error)finish(null,failure(data.error));
    else if(data.report)finish(data);
  };
  return {result,cancel:()=>finish(null,failure('Computation stopped.','STOPPED'))};
}
