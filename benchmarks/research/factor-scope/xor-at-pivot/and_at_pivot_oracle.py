"""Exact signed AND contraction scout for the next same-pivot experiment."""
from and_or_preflight import supports
from collections import defaultdict
from itertools import product
from fractions import Fraction as F
import json,re,sys
from pathlib import Path

def prepare(path):
    sites=defaultdict(list); weights=defaultdict(dict)
    for l in Path(path).read_text().splitlines():
        t=l.split()
        if not t or t[0]=='p':continue
        if t[0]=='c':
            if t[1:3]==['p','weight']:
                v=int(t[3]);weights[abs(v)][v>0]=tuple(map(F,t[4:6]))
            continue
        c=tuple(map(int,t[:-1]))
        for v in set(map(abs,c)):sites[v].append(c)
    return sites,weights

def proposed(clauses,v,w):
    if len(clauses)!=3 or any(len(c)!=len(set(map(abs,c))) for c in clauses):return None
    c=[c for c in clauses if len(c)==3]
    if len(c)!=1:return None
    out=next(l for l in c[0] if abs(l)==v)
    pins=sorted((-l for l in c[0] if abs(l)!=v),key=abs)
    if any(not any(set(c)=={-out,p} for c in clauses) for p in pins):return None
    if w[0]==w[1]:return None
    key=tuple(abs(x) for x in pins)
    vals=[w[int((a==(pins[0]>0) and b==(pins[1]>0))==(out>0))] for b,a in product((False,True),repeat=2)]
    for i,val in enumerate(vals):
        p={key[0]:bool(i&1),key[1]:bool(i&2)}
        explicit=[w[h] for h in (False,True) if supports(clauses,{**p,v:h})]
        assert explicit==[val]
    return key

if __name__=='__main__':
    sites,w=prepare(sys.argv[1])
    piv={int(v):(int(t),int(b)) for t,v,b in re.findall(r'step=(\d+) pivot=(\d+) bucket=(\d+)',Path(sys.argv[2]).read_text())}
    count=early=0
    for v,c in sites.items():
        wt=[w[v].get(bool(s),(F(1),F(0))) for s in (0,1)]
        r=proposed(c,v,wt)
        if r:
            count+=1
            if v in piv and piv[v][1]==4 and all(piv[v][0]<piv.get(i,(10**9,0))[0] for i in r):
                early+=1
    print(json.dumps(dict(weighted_two_parent_AND=count,exact_rows=4*count,
                         legacy_helper_first=early,max_avoided_input_cells=18*early)))
