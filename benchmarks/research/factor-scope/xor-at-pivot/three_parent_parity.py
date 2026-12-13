"""Independent exact oracle and shape scout for 3-input parity (not a solver arm)."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import json,sys

def oracle():
    def add(a,b):return a[0]+b[0],a[1]+b[1]
    def weight(h):return [(F(2,7),F(-3,11)),(F(-5,7),F(13,17))][h]
    for shift in (0,1):
        forbidden=[a for a in product((0,1),repeat=4) if ((sum(a)&1)!=shift)]
        cnf=[tuple(-(i+1) if b else i+1 for i,b in enumerate(t)) for t in forbidden]
        for parents in product((0,1),repeat=3):
            def exhaustive(clauses):
                out=(F(0),F(0));support=0
                for h in (0,1):
                    m=(*parents,h)
                    if all(any(bool(m[abs(l)-1])==(l>0) for l in c) for c in clauses):
                        out=add(out,weight(h));support+=1
                return support,out
            assert exhaustive(cnf)==(1,weight((sum(parents)&1)^shift))
            bad=next(i for i,t in enumerate(forbidden) if t[:3]==parents)
            assert exhaustive(cnf[:bad]+cnf[bad+1:])==(2,add(weight(0),weight(1)))
    return dict(shifts=2,parents_checked=16,missing_clause_refusals=16)
def survey(p):
    groups=defaultdict(list); occ=Counter(); w=defaultdict(lambda:{})
    for l in Path(p).read_text().splitlines():
        t=l.split()
        if not t or t[0]=='p':continue
        if t[0]=='c':
            if t[1:3]==['p','weight']:
                lit=int(t[3]);w[abs(lit)][lit>0]=tuple(map(F,t[4:6]))
            continue
        c=tuple(map(int,t[:-1]));s=tuple(sorted(set(map(abs,c))));occ.update(s)
        if len(s)==len(c)==4:groups[s].append(sum((l<0)<<s.index(abs(l)) for l in c))
    both=({i for i in range(16) if i.bit_count()%2==b} for b in (0,1));a,b=both
    full=[s for s,m in groups.items() if len(m)==8 and set(m) in (a,b)]
    e=[s for s in full if any(occ[v]==8 and w[v].get(True,(F(1),F(0)))!=w[v].get(False,(F(1),F(0))) for v in s)]
    return dict(file=p,complete_4var_parity=len(full),isolated_weighted_sites=len(e))
if __name__=='__main__':
    print(json.dumps(oracle()))
    for p in sys.argv[1:]:print(json.dumps(survey(p)))
