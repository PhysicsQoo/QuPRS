"""Structural preflight only. Four distinct parity clauses, no other hard consumer of output."""
from collections import Counter,defaultdict
from pathlib import Path
import json,sys
def scan(p):
 t=[l.split() for l in Path(p).read_text().splitlines() if l.strip()]
 assert t[0][:2]==['p','cnf'] and t[1]==['c','t','wmc']
 n=int(t[0][2]); weights={}; clauses=[]
 for x in t[2:]:
  if x[0]=='c':weights[int(x[3])]=(x[4],x[5])
  else:clauses.append(tuple(map(int,x[:-1])))
 occ=Counter(v for c in clauses for v in set(map(abs,c)))
 blocks=defaultdict(list)
 for i,c in enumerate(clauses):
  sc=tuple(sorted(set(map(abs,c))))
  if len(c)==len(sc)==3:
   mask=sum((l<0)<<sc.index(abs(l)) for l in c)
   blocks[sc].append((i,mask))
 even={0,3,5,6};odd={1,2,4,7}
 eligible=[];nblocks=0
 for sc,r in blocks.items():
  masks={b for _,b in r}
  if len(r)==4 and masks in (even,odd):
   nblocks+=1
   for v in sc:
    if occ[v]==4:
     eligible.append((sc,v,masks==even))
 return dict(file=str(p),n=n,clauses=len(clauses),parity_groups=nblocks,eligible=len(eligible),
     explicit_helper_weights=sum(v in weights or -v in weights for _,v,_ in eligible),
     eligible_ids=eligible)
for p in sys.argv[1:]:print(json.dumps(scan(p)))
