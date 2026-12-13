"""Offline one-step structural scoring over a fixed-prefix factor-scope replay."""
import ast,collections,json,re,sys,time,statistics
from pathlib import Path

SCOPE=r'^PREJOIN_SCOPE index=(\d+) pivot=(None|Some\((\d+)\)) output=(\[.*?\]) input=(\[.*\]) cells=(\d+) direct=(\w+) live=(\d+)$'
BASE=('width','fill','arity')
# These fixed, unfitted features are all structural, not arithmetic costs.
EXTRA=('net_cells','overlap_work','next_min_neighbor_width','next_peak_neighbor_width','next_neighbor_work','next_delta_work')
OUTCOMES=('cmul','add','reads','writes','table_bytes','new_clones','ops')

def mask(ids):
    return sum(1 << i for i in ids)
def indices(bits):
    while bits:
        b=bits & -bits
        yield b.bit_length()-1
        bits^=b

def read(log):
    ops=[]
    for i,_,pivot,out,ins,n,_,_ in re.findall(SCOPE,log,re.M):
        assert int(i)==len(ops)
        o=mask(ast.literal_eval(out))
        inputs=tuple(mask(x) for x in ast.literal_eval(ins))
        assert int(n)==1<<o.bit_count()
        ops.append((int(pivot) if pivot else None,o,inputs))
    assert ops
    return ops

def initial(ops):
    # A source scope is introduced only at its first observed deficit.
    # Scope counts, not factor IDs or numerical cells, suffice here.
    source=collections.Counter()
    live=collections.Counter()
    for _,out,ins in ops:
        for x in ins:
            if not live[x]:
                source[x]+=1; live[x]+=1
            live[x]-=1
        live[out]+=1
    return source

def advance(state,ops):
    state=state.copy()
    for _,out,ins in ops:
        for x in ins:
            assert state[x]>0
            state[x]-=1
        state[out]+=1
    return +state

def snapshot(ops):
    src=initial(ops)
    state=src.copy(); start=0; step=0
    for i,(v,out,ins) in enumerate(ops):
        if v is not None:
            yield step,v,+state,i+1,start
            state=advance(state,ops[start:i+1])
            step+=1;start=i+1

def build(state):
    graph=collections.defaultdict(int)
    inc=collections.defaultdict(collections.Counter)
    n_touch=0
    for s,n in state.items():
        for v in indices(s):
            inc[v][s]+=n
            graph[v]|=s ^ (1<<v)
            n_touch+=1
    return graph,inc,n_touch

def feature(ctx,x):
    graph,inc,_=ctx
    b=1<<x; near=graph[x]; incident=inc[x]
    width=near.bit_count()
    arity=sum(incident.values())
    fill=0; cells_gone=0; common=collections.Counter(); visits=0
    for scope,n in incident.items():
        cells_gone+=n*(1<<scope.bit_count())
        for u in indices(scope ^ b):
            common[u]+=n
            visits+=1
    peak=0; lowest=None; total=diff=overlap=0
    for u in indices(near):
        U=1<<u; old=graph[u]
        obs=(near & ~(old | U)).bit_count()
        fill+=obs
        new_deg=((old|near)&~(U|b)).bit_count()
        ord_=sum(inc[u].values())
        new_count=ord_+1-common[u]
        old_deg=old.bit_count()
        ob=(1<<new_deg)*new_count
        total+=ob; diff+=ob-(1<<old_deg)*ord_
        peak=max(peak,new_deg)
        lowest=new_deg if lowest is None else min(lowest,new_deg)
        overlap+=common[u]*(common[u]-1)//2
    assert fill%2==0
    return dict(width=width,fill=fill//2,arity=arity,net_cells=(1<<width)-cells_gone,overlap_work=overlap,
        next_min_neighbor_width=lowest or 0,next_peak_neighbor_width=peak,next_neighbor_work=total,next_delta_work=diff,
        bucket_mask_visits=len(incident),bucket_incidence_visits=visits,neighbors=width)

def baseline(ctx,x):
    graph,inc,_=ctx; near=graph[x]
    fill=sum((near & ~(graph[u] | (1<<u))).bit_count() for u in indices(near))//2
    return near.bit_count(),fill,sum(inc[x].values())

def delta_state(state,v):
    incident=[s for s in state if s&(1<<v)]
    out=0; expected=state.copy()
    for s in incident:
        out|=s
        del expected[s]
    expected[out&~(1<<v)]+=1
    return +expected

def sign(a):
    return (a>0)-(a<0)

def grade(rows):
    result={}
    for f in BASE+EXTRA+('traditional',):
        d={}
        for metric in OUTCOMES:
            counters=collections.Counter()
            for r in rows:
                if f=='traditional':
                    new=tuple(r['new_features'][k] for k in BASE)
                    old=tuple(r['old_features'][k] for k in BASE)
                    a=(new>old)-(new<old)
                else:
                    a=sign(r['new_features'][f]-r['old_features'][f])
                b=sign(r['full_new'][metric]-r['full_old'][metric])
                counters['total']+=1
                if not a:counters['prediction_tie']+=1
                elif not b:counters['outcome_tie']+=1
                elif a==b:counters['agree']+=1
                else:counters['disagree']+=1
            d[metric]=dict(counters)
        result[f]=d
    return result

def main():
    rows=[]
    micros=[];build_micros=[];baseline_micros=[]
    for line in Path(sys.argv[1]).read_text().splitlines():
        r=json.loads(line)
        if r['rc']!=0 or r.get('reference_status','PASS')!='PASS':continue
        case,step,v,u=(r[k] for k in ('case','step','old','new'))
        base=read(Path(case+'-pivot-base.log').read_text())
        alt=read(Path(r['receipt']+'.log').read_text())
        st,pivot,prefix,end,start=next(x for x in snapshot(base) if x[0]==step)
        assert v==pivot and start==r['prefix_ops'] and base[:start]==alt[:start]
        end_alt=next(i+1 for i in range(start,len(alt)) if alt[i][0] is not None)
        assert alt[end_alt-1][0]==u
        samples=[];bt=[];bare=[]
        for _ in range(25):
            t=time.perf_counter_ns(); ctx=build(prefix); m=time.perf_counter_ns()
            a,b=feature(ctx,v),feature(ctx,u); q=time.perf_counter_ns()
            u0=baseline(ctx,v);u1=baseline(ctx,u);z=time.perf_counter_ns()
            assert u0==tuple(a[k] for k in BASE) and u1==tuple(b[k] for k in BASE)
            samples.append((q-m)/2/1000);bt.append((m-t)/1000);bare.append((z-q)/2/1000)
        for arm,p,ops,i,o in ((a,v,base,start,end),(b,u,alt,start,end_alt)):
            assert delta_state(prefix,p)==advance(prefix,ops[i:o])
        assert (a['width'],a['fill'],a['arity'])==(r['width'],r['fill'],r['arity'])
        assert (b['width'],b['fill'],b['arity'])==(r['new_width'],r['new_fill'],r['new_arity'])
        us=statistics.median(samples); bu=statistics.median(bt)
        micros.append(us);build_micros.append(bu);baseline_micros.append(statistics.median(bare))
        rows.append(dict(**r,old_features=a,new_features=b,feature_us=us,snapshot_us=bu,state_scope_incidence=ctx[2]))
    print(json.dumps(dict(rows=rows,grade=grade(rows),
        width_fill_ties_grade=grade([r for r in rows if r['width']==r['new_width'] and r['fill']==r['new_fill']]),
        full_structural_ties_grade=grade([r for r in rows if all(r['new_features'][f]==r['old_features'][f] for f in BASE)]),
        feature_median_us=statistics.median(micros) if micros else None,
        baseline_median_us=statistics.median(baseline_micros) if baseline_micros else None,
        snapshot_median_us=statistics.median(build_micros) if build_micros else None)))
if __name__=='__main__': main()
