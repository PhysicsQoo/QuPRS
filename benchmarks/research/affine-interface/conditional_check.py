from pathlib import Path
from interface import simplify,extract
import argparse,json
parser=argparse.ArgumentParser(description='Check a bounded affine interface against CNF enumeration')
parser.add_argument('cnf',type=Path)
p=parser.parse_args().cnf
data=p.read_text().splitlines()
weighted=set();cs=set()
for ln in data:
    t=ln.split()
    if t[:3]==['c','p','weight']:weighted.add(abs(int(t[3])))
    elif t and t[0] not in ('c','p'):
        l=set(map(int,t[:-1]))
        if not any(-x in l for x in l):cs.add(tuple(sorted(l,key=abs)))
cs,units=simplify(cs);packets,other=extract(cs)
# Select the one supported affine component that contains hidden variables.
external=weighted|{abs(l) for c in other for l in c}
hidden_candidates={j for s in packets for j in s}-external
if not hidden_candidates: raise SystemExit('No closed affine internal variables')
seed=min(hidden_candidates)
vs={seed}
while True:
    new=vs|{j for s in packets if vs.intersection(s) for j in s}
    if new==vs:break
    vs=new
b=sorted(vs&external);h=sorted(vs-external)
if len(b)>10 or len(h)>8: raise SystemExit('Enumeration cap exceeded')
index={j:i for i,j in enumerate(b+h)}
packet_clauses=[c for c in (cs-other) if set(map(abs,c))<=vs]
masks=[(sum(1<<index[abs(l)] for l in c),sum(1<<index[abs(l)] for l in c if l<0)) for c in packet_clauses]
rows=[(sum(1<<index[j] for j in s),rhs) for s,rhs in packets.items() if set(s)<=vs]
ranks={}
for m,r in rows:
    while m>>len(b):
        j=m.bit_length()-1
        if j not in ranks:ranks[j]=(m,r);break
        q,t=ranks[j];m^=q;r^=t
    else:ranks.setdefault(-1,[]).append((m,r))
constraints=ranks.get(-1,[])
hist={};all_counts=[]
for x in range(1<<len(b)):
    estimate=(1<<(len(h)-sum(j>=0 for j in ranks)))*all((x&m).bit_count()%2==r for m,r in constraints)
    actual=sum(all((x|(y<<len(b)))&m!=bad for m,bad in masks) for y in range(1<<len(h)))
    assert estimate==actual,(x,estimate,actual)
    hist[actual]=hist.get(actual,0)+1;all_counts.append(actual)
print(json.dumps(dict(interface_ids=b,hidden_ids=h,source_clauses=len(masks),counts_histogram=hist,counts=all_counts,boundary_rank=len(constraints)),indent=2))
