"""Scout only: infer tentative output by greatest ID; proof still needs consumer provenance."""
import json,sys
from collections import defaultdict,Counter
from fractions import Fraction as F
from itertools import product
from pathlib import Path
def inspect(path):
 groups=defaultdict(list);occ=Counter();w=defaultdict(dict)
 for l in Path(path).read_text().splitlines():
  t=l.split()
  if not t or t[0]=='p':continue
  if t[0]=='c':
   if t[1:3]==['p','weight']:
    v=int(t[3]);w[abs(v)][v>0]=tuple(map(F,t[4:6]))
   continue
  c=list(map(int,t[:-1]));s=tuple(sorted(set(map(abs,c))));occ.update(s)
  if len(c)==len(s)==3:groups[s].append(sum((x<0)<<s.index(abs(x)) for x in c))
 valid={s for s,m in groups.items() if len(m)==4 and set(m) in ({0,3,5,6},{1,2,4,7})}
 rosters=defaultdict(list)
 for s in valid:rosters[s[-1]].append(s)
 defs={v:x[0] for v,x in rosters.items() if len(x)==1}
 consumer=Counter(p for s in defs.values() for p in s[:-1])
 eligible={v for v,s in defs.items() if occ[v]==4*(1+consumer[v]) and w[v].get(False,(1,0))==w[v].get(True,(1,0))}
 chains=[(v,p) for v,s in defs.items() for p in s[:-1] if p in eligible and consumer[p]==1 and occ[v]==4]
 return dict(path=path,ternary_parity=len(valid),unambiguous_tentative_defs=len(defs),two_step_single_consumer_candidates=len(chains))
def exact_chain_control():
 # h=x XOR y, z=h XOR u. Sum both helpers explicitly, then compare one copy
 # of their literal weight on the unique legal extension for every parent.
 w=lambda h,z: (F((1+2*h)*(3+z),13),F((-1)**h*(2+z),17))
 for x,y,u in product((0,1),repeat=3):
  terms=[w(h,z) for h,z in product((0,1),repeat=2) if h==x^y and z==h^u]
  assert len(terms)==1 and terms[0]==w(x^y,x^y^u)
 return dict(checked_parent_assignments=8)
if __name__=='__main__':
 print(json.dumps(exact_chain_control()))
 for f in sys.argv[1:]:print(json.dumps(inspect(f)))
