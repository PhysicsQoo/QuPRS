"""Admission witness for the existing encoder's ordered two-input AND emitter.

Detect only consecutive [-z,x], [-z,y], [z,-x,-y] at their original positions.
If z ever occurs elsewhere or its two exact decimal weights agree, do not
replace it. This replay proves order/byte reconstruction before changing the
encoder; it does not claim that today's encoder avoids constructing clauses.
"""
from pathlib import Path
from fractions import Fraction
import sys

def match(a,b,c):
    if [len(a),len(b),len(c)]!=[2,2,3]:return None
    z,x,y=c[0],a[1],b[1]
    if z>0 and tuple(a)==(-z,x) and tuple(b)==(-z,y) and tuple(c)==(z,-x,-y) and len({abs(x),abs(y),z})==3:
        return z,x,y
    return None

def census(path):
    raw=Path(path).read_bytes()
    lines=raw.splitlines(keepends=True)
    tokens=[l.split() for l in lines]
    rows={}
    for t in tokens:
        if t[:3]==[b"c",b"p",b"weight"]:
            rows[int(t[3])]=tuple(Fraction(x.decode()) for x in t[4:6])
    clauses={i:tuple(map(int,t[:-1])) for i,t in enumerate(tokens) if t and t[0] not in [b"p",b"c"]}
    counts={}
    for c in clauses.values():
        for v in {abs(l) for l in c}:counts[v]=counts.get(v,0)+1
    reconstructed=list(lines)
    accepted=0
    for i,c in clauses.items():
        found=match(c,clauses.get(i+1,()),clauses.get(i+2,()))
        if found is None:continue
        z,x,y=found
        if counts[z]!=3 or rows.get(z,(1,0))==rows.get(-z,(1,0)):continue
        chunk=[f"{-z} {x} 0\n",f"{-z} {y} 0\n",f"{z} {-x} {-y} 0\n"]
        chunk=[s.encode() for s in chunk]
        if lines[i:i+3]!=chunk:continue
        reconstructed[i:i+3]=chunk
        accepted+=1
    assert b"".join(reconstructed)==raw
    print(path,dict(ordered_records=accepted,expanded_row_vectors=3*accepted))
if __name__=='__main__':
    assert match((-3,-1),(-3,2),(3,1,-2))==(3,-1,2)
    assert match((-3,-1),(-3,1),(3,1,-1)) is None
    assert match((-3,-1),(-3,2),(-3,1,-2)) is None
    for p in sys.argv[1:]:census(p)
