"""Fixed-CNF complex precision attribution; not a product acceptance override."""
import argparse,json,re
from decimal import Decimal,getcontext
from fractions import Fraction
from pathlib import Path
getcontext().prec=190
N=r'[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?'
def raw(text):
    m=re.search(rf'real=({N}) imag=({N})',text)
    if not m:raise ValueError('missing native count')
    return tuple(map(Decimal,m.groups()))
def gpmc(text):
    m=re.search(r'^c s exact double prec-sci (\S+)$',text,re.M)
    if not m:raise ValueError('missing GPMC complex count')
    t=m[1]; z=re.fullmatch(rf'({N})((?=[+-]){N})i',t)
    return tuple(map(Decimal,z.groups())) if z else ((Decimal(0),Decimal(t[:-1])) if t.endswith('i') else (Decimal(t),Decimal(0)))
def magnitude(z):return sum(x*x for x in z).sqrt()
def delta(a,b):return magnitude(tuple(x-y for x,y in zip(a,b)))
def ampl_bounds(cnf,support):
    n=None;k=0
    eps=Fraction(1,10**29)
    for l in cnf.splitlines():
        t=l.split()
        if t[:2]==['p','cnf']:n=int(t[2])
        elif t[:3]==['c','p','weight']:
            re_,im=map(Fraction,t[4:6])
            assert (1-eps)**2<=re_*re_+im*im<=(1+eps)**2
            k+=1
    assert n and k
    ed=Decimal(eps.numerator)/Decimal(eps.denominator)
    return [str(support*(1-ed)**n),str(support*(1+ed)**n)],n,k
def main():
    p=argparse.ArgumentParser()
    p.add_argument('cnf',type=Path);p.add_argument('normalization_pow2',type=int)
    p.add_argument('--guard',type=Decimal,default=Decimal('1e-8'))
    a=p.parse_args()
    Z=Decimal(2)**a.normalization_pow2
    results={};rows=[]
    for l in Path('statuses.tsv').read_text().splitlines():
        solver,d,order,rc=l.split(); d=int(d); k=(solver,d,order)
        n=Path(f'{solver}-{d}-{order}.out').read_text()
        row=dict(solver=solver,digits=d,order=order,exit=int(rc))
        if not int(rc):
            r=(raw if solver=='raw' else gpmc)(n);results[k]=r
            norm=[x/Z for x in r]; distance=(2-2*magnitude(norm)).sqrt()
            row.update(count=list(map(str,r)),normalized=list(map(str,norm)),normalized_magnitude=str(magnitude(norm)),
                       projective_distance=str(distance),guard=str(a.guard),distance_decision='NEQ' if distance>a.guard else 'below_guard')
        rows.append(row)
    target=results['gpmc',130,'baseline']; ref=magnitude(target)
    gaps=[]
    for d in (30,60,100,130):
        x=results['raw',d,'baseline'];y=results['gpmc',d,'baseline']
        e=delta(x,y);z=e/ref
        gaps.append(dict(digits=d,abs_gap=str(e),real_abs=str(abs(x[0]-y[0])),imag_abs=str(abs(x[1]-y[1])),
                normalized_gap=str(e/Z),relative_gap=str(z),
                reliable_digits_est=-z.log10(),
                raw_order_gap=str(delta(x,results['raw',d,'alternate'])),
                gpmc_preprocess_gap=str(delta(y,results['gpmc',d,'pp_ee_off']))))
    for g in gaps:g['reliable_digits_est']=str(g['reliable_digits_est'])
    dense=json.loads(Path('dense.jsonl').read_text().splitlines()[-1])
    # Dense oracle computes Tr(L†R), whereas the miter uses Tr(L R†).
    d=(Decimal(dense['real']),-Decimal(dense['imag']))
    support=int(re.search(r'^c s exact arb int (\d+)$',Path('gpmc-support.out').read_text(),re.M)[1])
    ab,n,k=ampl_bounds(a.cnf.read_text(),support)
    print(json.dumps(dict(rows=rows,precision_gaps=gaps,normalized_dense=list(map(str,d)),
        normalized_high_precision=list(map(str,[x/Z for x in target])),
        dense_complex_gap=str(delta(d,[x/Z for x in target])),
        dense_magnitude_gap=str(abs(magnitude(d)-ref/Z)),
        assignments=support,absolute_term_sum_bounds=ab,conditioning_log10_bounds=[str((Decimal(x)/ref).log10()) for x in ab],
        variables=n,weight_rows=k)))
if __name__=='__main__':main()
