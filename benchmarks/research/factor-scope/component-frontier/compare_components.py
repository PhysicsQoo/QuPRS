"""Serial fixed-CNF comparison, shared six seconds per arm. Linux diagnostic."""
import argparse, subprocess, os, json, tempfile, time, re, sys
from pathlib import Path
from decimal import Decimal as D, localcontext

P=argparse.ArgumentParser()
P.add_argument('binary',type=Path)
P.add_argument('whole',type=Path)
P.add_argument('parts',type=Path,nargs='*')
P.add_argument('--splitter',type=Path)
P.add_argument('--repeat',type=int,default=7)
P.add_argument('--digits',type=int,default=30)
a=P.parse_args()
M=re.compile(r'sat=(true|false) re=(\S+) im=(\S+) elapsed_ns=(\d+)')
env={k:v for k,v in os.environ.items() if not k.startswith('RAWMOCS_RESEARCH_')}
def run(lane):
    start=time.monotonic_ns()
    limit=start+6_000_000_000
    seen=[]
    split_ns=None
    owned_tmp=None
    parts=a.parts
    if lane=='external-build':
        owned_tmp=tempfile.TemporaryDirectory()
        t=time.monotonic_ns()
        r=subprocess.run([sys.executable,str(a.splitter.resolve()),str(a.whole.resolve())],
                         cwd=owned_tmp.name,capture_output=True,timeout=6)
        split_ns=time.monotonic_ns()-t
        if r.returncode: return dict(rc=r.returncode,children=[])
        parts=sorted(Path(owned_tmp.name).glob('component-*.cnf'))
        if not parts:return dict(rc=1,children=[])
    with localcontext() as cx:
        cx.prec=2*a.digits+64
        X,Y,support=D(1),D(0),True
        for f in parts if lane.startswith('external') else (a.whole,):
            left=(limit-time.monotonic_ns())/1e9
            if left<=0: return dict(rc=124,children=seen)
            with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
                cmd=['timeout','-k','0.1',str(left),str(a.binary.resolve()),
                     'once' if lane.startswith('external') else lane,str(f.resolve()),str(a.digits)]
                p=subprocess.Popen(cmd,stdout=out,stderr=err,env=env)
                _,st,usage=os.wait4(p.pid,0)
                p.returncode=os.waitstatus_to_exitcode(st)
                out.seek(0); err.seek(0)
                line=out.read().decode(); log=err.read().decode()
                seen.append(dict(input=f.name,rc=p.returncode,rss_kib=usage.ru_maxrss,
                     stdout=line,stderr=log))
                match=M.search(line)
                if p.returncode!=0 or not match:
                    return dict(rc=p.returncode or 1,children=seen)
                sat,x,y,_=match.groups();x,y=D(x),D(y)
                support &= sat=='true'
                X,Y=X*x-Y*y,X*y+Y*x
    elapsed=time.monotonic_ns()-start
    if elapsed>6_000_000_000:return dict(rc=124,children=seen)
    return dict(rc=0,children=seen,external_split_ns=split_ns,elapsed_ns=elapsed,peak_child_rss_kib=max(t['rss_kib'] for t in seen),
                raw_re=str(X),raw_im=str(Y),sat=support)
order=['legacy','once','split']+(['external'] if a.parts else [])
if a.splitter: order+=['external-build']
for i in range(a.repeat):
    # Alternate orientation; the external arm rotates across sample position.
    rotated=order[i%len(order):]+order[:i%len(order)]
    if i%2:rotated.reverse()
    for lane in rotated:
        print(json.dumps(dict(round=i,arm=lane,digits=a.digits,**run(lane))),flush=True)
