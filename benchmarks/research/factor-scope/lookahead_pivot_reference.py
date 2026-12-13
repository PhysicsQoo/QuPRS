"""Align shared operation prefixes; compare local pivot group and full replay."""
from collections import Counter
from decimal import Decimal,getcontext
from pathlib import Path
import json,re,sys
getcontext().prec=100
A=r'^PREJOIN_ARITH index=(\d+) pivot=(\w+) inputs=(\d+) direct=(\w+) zeros=(\d+) identity=(\d+) cmul=(\d+) absent=(\d+) merges=(\d+)$'
H=r'^PREJOIN_HEAP index=(\d+) slots=(\d+) table_bytes=(\d+) reuse=(\d+) alloc_ns=(\d+) loop_ns=(\d+)$'
S=r'^PREJOIN_SCOPE index=(\d+) pivot=(None|Some\(\d+\)) output=(\[.*?\]) input=(\[.*\]) cells=(\d+) direct=(\w+) live=(\d+)$'
def stats(log):
    heap={int(i):tuple(map(int,rest)) for i,*rest in re.findall(H,log,re.M)}
    ar={int(i):(pivot=='true',int(arity),direct=='true',*map(int,counts)) for i,pivot,arity,direct,*counts in re.findall(A,log,re.M)}
    density={int(i):(int(p),int(o)) for i,p,o in re.findall(r"^PIVOT_DENSITY index=(\d+) products=(\d+) outputs=(\d+)$",log,re.M)}
    seq={}
    for i,pivot,scope,inputs,slots,direct,live in re.findall(S,log,re.M):
        i=int(i); slots=int(slots)
        ap,arity,d,z,one,cmul,absent,add=ar[i]
        sized,bytes_,reuse,_,_=heap[i]
        assert slots==sized and d==(direct=='true') and ap==(pivot!='None')
        visits=slots*(1+ap)
        present=visits-absent-add
        assert 0<=reuse<=present<=slots
        prod,nonzero=density[i]
        assert 0<=prod<=visits-absent and 0<=nonzero<=present
        seq[i]=((pivot,scope,inputs),dict(ops=1,cmul=cmul,add=add,zero=z,one=one,unsupported=absent,nonzero_products=prod,nonzero_outputs=nonzero,
                   supported_branches=visits-absent,branches=visits,reads=2*visits if d else z+one+cmul+absent,
                   writes=slots,supported_writes=present,table_bytes=bytes_,new_clones=present-reuse,reuse=reuse))
    assert set(seq)==set(heap)==set(ar)==set(density)==set(range(len(seq)))
    return list(seq.values())
def sums(rows):
    result=Counter()
    for _,r in rows:result.update(r)
    return dict(result)
def group(rows,n):
    for k in range(n,len(rows)):
        if rows[k][0][0]!='None':return rows[n:k+1]
    raise ValueError("No pivot after prefix")
num=r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
def gpmc(log):
    t=re.search(r"^c s exact double prec-sci (\S+)$",log,re.M)[1]
    m=re.fullmatch(f"({num})((?=[+-]){num})i",t)
    return tuple(map(Decimal,m.groups())) if m else ((0,Decimal(t[:-1])) if t.endswith('i') else (Decimal(t),0))
def raw(log):
    assert 'route=Prejoin precision=Digits30' in log
    return tuple(map(Decimal,re.search(f"real=({num}) imag=({num})",log).groups()))
def run():
    fixed={}
    for l in Path('fixed.jsonl').read_text().splitlines():
        r=json.loads(l)
        if r['solver']=='gpmc' and r['rc']==0:fixed[r['case']+'-'+r['encoder']]=gpmc(r['out'])
    for l in Path('pivot-experiments.jsonl').read_text().splitlines():
        r=json.loads(l); case=r['case']; receipt=Path(r['receipt']); a=Path(case+'-pivot-base.log').read_text(); b=receipt.with_suffix('.log').read_text()
        ref=fixed.get(case)
        if ref is None:ref=gpmc(Path(case+'.gpmc').read_text())
        if r['rc']!=0: print(json.dumps(dict(**r,condition=b.splitlines()[-1])));continue
        left=stats(a); right=stats(b)
        n=int(re.search(r'prefix_ops=(\d+)',b)[1]); assert left[:n]==right[:n]
        old=group(left,n); new=group(right,n)
        assert old[-1][0][0]==f"Some({r['old']})" and new[-1][0][0]==f"Some({r['new']})"
        z=raw(receipt.with_suffix('.out').read_text())
        err=sum((q-x)**2 for q,x in zip(z,ref)).sqrt()/max(1,*(abs(x) for x in ref))
        z0=raw(Path(case+'-pivot-base.out').read_text())
        err0=sum((q-x)**2 for q,x in zip(z0,ref)).sqrt()/max(1,*(abs(x) for x in ref))
        accepted=err<Decimal('1e-24') and err0<Decimal('1e-24')
        print(json.dumps(dict(**r,prefix_ops=n,error_relative=str(err),baseline_error_relative=str(err0),
              reference_status='PASS' if accepted else 'HOLD',
              local_old=sums(old),local_new=sums(new),full_old=sums(left),full_new=sums(right))))
if __name__=='__main__':run()
