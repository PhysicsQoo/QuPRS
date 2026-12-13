"""Conservative structure probe. No constraint or weight is changed in input."""
from collections import defaultdict
from pathlib import Path
import hashlib,json,sys
def simplify(clauses):
    units={}
    while todo:=[c[0] for c in clauses if len(c)==1]:
        for lit in todo:
            v=lit>0
            if abs(lit) in units and units[abs(lit)]!=v:return {()},units
            units[abs(lit)]=v
        clauses={tuple(l for l in c if abs(l) not in units) for c in clauses
                 if not any(units.get(abs(l))==(l>0) for l in c)}
    return clauses,units

def extract(clauses):
    groups=defaultdict(set)
    for c in clauses:
        if len(c) in (2,3) and len(set(map(abs,c)))==len(c):
            groups[tuple(map(abs,c))].add(c)
    packets={};other=set(clauses)
    for s,cs in groups.items():
        bad_parity={sum(l<0 for l in c)%2 for c in cs}
        if len(bad_parity)==1 and len(cs)==1<<(len(s)-1):
            packets[s]=1-bad_parity.pop();other-=cs
    return packets,other

def rank(xs):
    piv={}
    for m in xs:
        while m:
            j=m.bit_length()-1
            if j not in piv:piv[j]=m;break
            m^=piv[j]
    return len(piv)

def analyze(p):
    data=p.read_bytes();weighted=set();clauses=set();n=None
    for ln in data.splitlines():
        t=ln.split()
        if not t:continue
        if t[:3]==[b'c',b'p',b'weight']:weighted.add(abs(int(t[3])))
        elif t[:2]==[b'p',b'cnf']:n=int(t[2])
        elif t[0]!=b'c':
            ls=set(map(int,t[:-1]));assert t[-1]==b'0'
            if not any(-x in ls for x in ls):clauses.add(tuple(sorted(ls,key=abs)))
    cs,units=simplify(clauses)
    packets,other=extract(cs)
    sizes={};parent={}
    def find(j):
        while j!=parent[j]:
            parent[j]=parent[parent[j]];j=parent[j]
        return j
    for s in packets:
        for j in s:parent.setdefault(j,j)
        for j in s[1:]:parent[find(j)]=find(s[0])
    for s in packets:sizes.setdefault(find(s[0]),[]).append(s)
    boundary=weighted|{abs(l) for c in other for l in c}
    out=[]
    for rs in sizes.values():
        vs=set().union(*map(set,rs));xy=vs&boundary;h=vs-xy
        r=rank(sum(1<<j for j in s) for s in rs)
        rh=rank(sum(1<<j for j in s if j in h) for s in rs)
        out.append(dict(total=len(vs),interface=len(xy),hidden=len(h),hidden_rank=rh,boundary_rank=r-rh,hidden_free=len(h)-rh,packets=len(rs),clauses_replaced=sum(1<<(len(s)-1) for s in rs)))
    return dict(file=p.name,sha256=hashlib.sha256(data).hexdigest(),n=n,deduped=len(clauses),pinned=len(units),
                residual=len(cs),non_packet_clauses=len(other),components=sorted(out,key=lambda x:(-x['interface'],-x['total'])))
if __name__=='__main__':
    for p in sys.argv[1:]:print(json.dumps(analyze(Path(p))))
