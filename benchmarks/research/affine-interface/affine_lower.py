"""Project hidden unweighted variables of complete parity packets, preserving WMC."""
from pathlib import Path
from collections import defaultdict
import argparse,json
from interface import simplify,extract

def members(mask):
    while mask:
        low=mask&-mask
        yield low.bit_length()-1
        mask^=low

def project(rows,hidden):
    """Pivot only hidden coordinates; remaining equations constrain boundary."""
    basis={}; boundary=[]
    for mask,bit in rows:
        for j in sorted(basis,reverse=True):
            if mask>>j&1:
                a,b=basis[j];mask^=a;bit^=b
        hp=mask&hidden
        if hp:basis[hp.bit_length()-1]=(mask,bit)
        elif mask or bit:boundary.append((mask,bit))
    return basis,boundary

def lower(data):
    clauses=set();weights=[];weighted=set()
    n=None; count=0
    for line in data.splitlines():
        t=line.split()
        if not t:continue
        if t[:3]==['c','p','weight']:
            weighted.add(abs(int(t[3])));weights.append(line)
        elif t[:2]==['p','cnf']:n,expected=map(int,t[2:])
        elif t[0]=='c' and t[1:2] in (['p'],['t']) and t!=['c','t','wmc']:
            raise ValueError("only ordinary weighted CNF is supported")
        elif t[0]!='c':
            assert t[-1]=='0'
            cs=set(map(int,t[:-1]));count+=1
            if not any(-l in cs for l in cs):clauses.add(tuple(sorted(cs,key=abs)))
    assert n is not None and expected==count
    simplified,units=simplify(clauses)
    if () in simplified:return data,dict(reason='unsat-control')
    packets,other=extract(simplified)
    boundary=weighted|{abs(l) for c in other for l in c}
    # Only group components containing hidden variables. All other packet
    # clauses remain untouched, so this is not a global CNF rewrite.
    parents={}
    def root(x):
        while parents[x]!=x:
            parents[x]=parents[parents[x]]
            x=parents[x]
        return x
    for s in packets:
        for v in s:parents.setdefault(v,v)
        for v in s[1:]:parents[root(v)]=root(s[0])
    groups=defaultdict(list)
    for s,b in sorted(packets.items()):
        groups[root(s[0])].append((s,b))
    out=set(other)|{(v if b else -v,) for v,b in units.items()}
    stats=[]
    def emit_equation(mask,bit):
        nonlocal n
        s=list(members(mask))
        if not s:
            if bit:out.add(())
            return
        z=s[0]
        for y in s[1:]:
            n+=1;k=n
            out.update(((-z,-y,-k),(z,y,-k),(z,-y,k),(-z,y,k)))
            z=k
        out.add((z if bit else -z,))
    for g in groups.values():
        old=set().union(*(set(s) for s,b in g))
        gone=old-boundary
        if not gone:
            # Reproduce the original complete assignments forbidden by the
            # affine equation. Each tuple is the clause violated by its bits.
            for s,b in g:
                for val in range(1<<len(s)):
                    if (val.bit_count()%2)!=b:out.add(tuple(-v if (val>>i)&1 else v for i,v in enumerate(s)))
            continue
        rows=[(sum(1<<v for v in s),b) for s,b in g]
        basis,reduced=project(rows,sum(1<<v for v in gone))
        # Old hidden nonpivots remain free and retain 2**free multiplicity.
        # Fix old pivot IDs once so they cannot contribute spurious factors 2.
        out.update((-v,) for v in basis)
        for mask,b in reduced:emit_equation(mask,b)
        stats.append(dict(hidden=len(gone),rank=len(basis),free=len(gone)-len(basis),boundary=len(old&boundary),rows_in=len(g),rows_out=len(reduced)))
    if not stats:return data,dict(reason='no eligible hidden IDs')
    result='\n'.join([f'p cnf {n} {len(out)}','c t wmc',*weights,*(' '.join(map(str,clause+(0,))) for clause in sorted(out))])+'\n'
    return result,dict(groups=stats,variables=n,clauses=len(out))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('old',type=Path);p.add_argument('new',type=Path);a=p.parse_args()
    out,meta=lower(a.old.read_text());a.new.write_text(out)
    print(json.dumps(meta))
