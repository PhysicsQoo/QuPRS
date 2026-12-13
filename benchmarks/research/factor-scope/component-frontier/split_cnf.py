"""Diagnostic splitter for known-valid weighted DIMACS. Never used for solver admission."""
import json, sys, hashlib
from pathlib import Path
from collections import defaultdict

raw=Path(sys.argv[1]).read_bytes()
header, marker, *records = [s.split() for s in raw.decode().splitlines() if s.strip()]
assert header[:2] == ['p','cnf'] and marker==['c','t','wmc']
n,declared=map(int,header[2:])
parent=list(range(n+1))
def find(v):
    while parent[v]!=v:
        parent[v]=parent[parent[v]];v=parent[v]
    return v
def join(x,y):
    x,y=find(x),find(y)
    if x!=y:parent[max(x,y)]=min(x,y)
clauses=[]; weights=[]
for t in records:
    assert t[-1]=='0'
    if t[0]=='c':
        assert t[1:3]==['p','weight'] and len(t)==7
        lit=int(t[3]); assert 1<=abs(lit)<=n
        weights.append((lit,*t[4:6]))
    else:
        c=tuple(map(int,t[:-1]))
        assert all(1<=abs(x)<=n for x in c)
        assert c, 'empty clause is immediate UNSAT, not a zero-weight factor'
        clauses.append(c)
        if any(-x in c for x in c):continue
        for x in c[1:]:join(abs(c[0]),abs(x))
assert len(clauses)==declared
groups=defaultdict(list);cs=defaultdict(list);ws=defaultdict(list)
for v in range(1,n+1):groups[find(v)].append(v)
for c in clauses:
    if not any(-x in c for x in c):
        cs[find(abs(c[0]))].append(c)
for l,r,i in weights:ws[find(abs(l))].append((l,r,i))
print(json.dumps({'whole_sha256':hashlib.sha256(raw).hexdigest(),'vars':n,'clauses':declared}))
for i,(p,vs) in enumerate(groups.items()):
    dest=Path(f'component-{i}.cnf')
    m={v:j+1 for j,v in enumerate(vs)}
    fix=lambda l:m[abs(l)]*(1 if l>0 else -1)
    out=[f'p cnf {len(vs)} {len(cs[p])}','c t wmc']
    out += [f'c p weight {fix(l)} {a} {b} 0' for l,a,b in ws[p]]
    out += [' '.join(str(fix(l)) for l in c)+' 0' for c in cs[p]]
    dest.write_text('\n'.join(out)+'\n')
    print(json.dumps({'component':dest.name,'vars':len(vs),'clauses':len(cs[p]),'weights':len(ws[p]),'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()}))
