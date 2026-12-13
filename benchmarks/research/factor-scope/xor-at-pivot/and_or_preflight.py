"""Complement-output AND test. Read-only CNF census, no integration."""
import json,sys
from collections import defaultdict
from itertools import product
from pathlib import Path
def supports(clauses,m):
 return all(any(m[abs(l)]==(l>0) for l in c) for c in clauses)
def exact_controls():
 for ps in product((False,True),repeat=2):
  for negate in (False,True):
   z=-3 if negate else 3
   p=[i if sign else -i for i,sign in zip((1,2),ps)]
   f=[{z,-p[0],-p[1]},{-z,p[0]},{-z,p[1]}]
   for x,y in product((False,True),repeat=2):
    expected=(x==ps[0] and y==ps[1]) ^ negate
    assert [h for h in (False,True) if supports(f,{1:x,2:y,3:h})]==[expected]
 print(json.dumps(dict(fully_grounded_cases=32)))
def scan(path):
 cs=defaultdict(list)
 for l in Path(path).read_text().splitlines():
  t=l.split()
  if not t or t[0] in ('p','c'):continue
  c=set(map(int,t[:-1]))
  if len(c)!=len(t)-1: continue
  for v in set(map(abs,c)):cs[v].append(c)
 hits=[0,0]
 for v,rows in cs.items():
  if len(rows) not in range(3,10):continue
  k=len(rows)-1
  for ix,z in enumerate((v,-v)):
   a=[c for c in rows if z in c]
   if len(a)!=1 or len(a[0])!=k+1 or -z in a[0]:continue
   pins={-l for l in a[0] if l!=z}
   if len({abs(l) for l in pins})!=k:continue
   if all({-z,p} in rows for p in pins):hits[ix]+=1
 return dict(path=path,signed_inputs_positive_output=hits[0],inverted_output=hits[1])
if __name__=='__main__':
 exact_controls()
 for path in sys.argv[1:]:print(json.dumps(scan(path)))
