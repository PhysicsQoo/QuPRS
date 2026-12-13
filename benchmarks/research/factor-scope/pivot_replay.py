"""Choose width-matched counterfactuals without reading arithmetic counters."""
import argparse,collections,json,os,re,subprocess
from pathlib import Path
LINE=r'^PIVOT_CANDIDATE step=(\d+) id=(\d+) chosen=(\w+) width=(\d+) arity=(\d+) fill=(\d+)$'
def slots(log):
    by=collections.defaultdict(list)
    for step,id_,chosen,width,arity,fill in re.findall(LINE,log,re.M):
        by[int(step)].append((chosen=='true',int(id_),int(width),int(arity),int(fill)))
    if not by:raise ValueError("No candidates in discover trace")
    for vals in by.values():assert sum(x[0] for x in vals)==1
    for lo,hi in ((0,1),(1,2),(2,3)):
        candidates=[]
        for step,x in by.items():
            if not lo*len(by)<=3*step<hi*len(by):continue
            origin=next(x0 for x0 in x if x0[0])
            _,v,w,a,f=origin
            if w<2:continue
            for chosen,q,z,h,g in x:
                if not chosen:
                    key=(abs(w-z), -abs(a-h), abs(f-g), step, q)
                    candidates.append((key,dict(step=step,old=v,new=q,width=w,new_width=z,arity=a,new_arity=h,fill=f,new_fill=g)))
        if candidates:yield min(candidates,key=lambda x:x[0])[1]

def main():
    p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('cases',type=Path);a=p.parse_args()
    flags={'RAWMOCS_RESEARCH_ARITH_TRACE':'1','RAWMOCS_RESEARCH_SCOPE_TRACE':'1','RAWMOCS_RESEARCH_HEAP_TRACE':'1'}
    for line in a.cases.read_text().splitlines():
        name,ps=line.split(maxsplit=1); f=Path(ps)
        for selected in slots(Path(name+'-pivot-base.log').read_text()):
            key=f"{selected['step']}:{selected['new']}"
            path=Path(f"{name}-pivot-{selected['step']}-{selected['new']}")
            env={k:v for k,v in os.environ.items() if not k.startswith('RAWMOCS_RESEARCH_')}
            env.update(flags,RAWMOCS_RESEARCH_PIVOT_INTERVENTION=key)
            with open(str(path)+'.out','w') as o,open(str(path)+'.log','w') as e:
                r=subprocess.run(['timeout','-k','.2','6','taskset','-c','0',str(a.binary.resolve()),'prejoin',str(f.resolve())],env=env,stdout=o,stderr=e)
            print(json.dumps(dict(case=name,rc=r.returncode,receipt=str(path),**selected)),flush=True)
if __name__=='__main__':main()
