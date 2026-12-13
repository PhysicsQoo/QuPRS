import argparse,hashlib,json,re,subprocess
from decimal import Decimal
from pathlib import Path
from rank_blocks import count
from test_rank_blocks import brute
P=Path(__file__).resolve().parent
GPMC_SHA="840f72c4cba7b3893f20064e9eb67c0c686a625dbdc8edc6c50331f80b3c608c"
ROOT=((1,0),(0,1),(-1,0),(0,-1))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def lift(n,gates):
    a=[(1<<j,0) for j in range(n)]; terms=[]
    for op,j,*v in gates:
        m,b=a[j]
        if op=="CX":
            q,r=a[v[0]];a[v[0]]=(q^m,r^b)
        elif op=="X":a[j]=(m,b^1)
        else:terms.append((m,b,1 if op=="S" else -1))
    return [(m^(1<<j),b) for j,(m,b) in enumerate(a) if m!=1<<j or b],terms
def gate_truth(n,gates,phase):
    re_=im=0
    for start in range(1<<n):
        x=start;k=phase
        for op,j,*arg in gates:
            b=(x>>j)&1
            if op=="CX":x^=b<<arg[0]
            elif op=="X":x^=1<<j
            else:k+=b*(1 if op=="S" else -1)
        if x==start:
            a,b=ROOT[k%4];re_+=a;im+=b
    return re_,im
def lower(n,eq,terms,phase):
    clauses=[];weights={};cache={}
    def new():
        nonlocal n
        n+=1;return n
    def xor(a,b):
        key=tuple(sorted((a,b)))
        if key not in cache:
            z=cache[key]=new();clauses.extend([(-a,-b,-z),(a,b,-z),(a,-b,z),(-a,b,z)])
        return cache[key]
    def parity(mask):
        j=[i+1 for i in range(mask.bit_length()) if mask>>i&1]
        if not j:return 0
        z=j[0]
        for i in j[1:]:z=xor(z,i)
        return z
    for m,b in eq:
        z=parity(m)
        if z:clauses.append((z if b else -z,))
        elif b:clauses.append(())
    for m,b,k in terms:
        z=parity(m);q=new()
        if z:clauses.extend([(-z,q),(z,-q)])
        else:clauses.append((-q,))
        weights[q]=ROOT[((b^1)*k)%4];weights[-q]=ROOT[(b*k)%4]
    q=new();clauses.append((q,));weights[q]=ROOT[phase%4]
    # Each Tseitin helper and weighted duplicate has exactly one permitted value.
    rec=[f"p cnf {n} {len(clauses)}","c t wmc"]
    rec.extend(f"c p weight {k} {a} {b} 0" for k,(a,b) in sorted(weights.items()))
    rec.extend(" ".join([*map(str,c),"0"]) for c in clauses)
    return "\n".join(rec)+"\n"
def call(exe,cnf,name):
    q=subprocess.run([str(exe),"-mode=1",str(cnf)],capture_output=True,text=True,check=True,timeout=6)
    cnf.with_suffix(".gpmc.log").write_text(q.stdout+q.stderr)
    token=next(line.split()[-1] for line in q.stdout.splitlines() if line.startswith("c s exact "))
    num=r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
    if not token.endswith("i"):return Decimal(token),Decimal(0)
    m=re.fullmatch(f"({num})((?=[+-]){num})i",token)
    return tuple(Decimal(t) for t in m.groups()) if m else (Decimal(0),Decimal(token[:-1]))
def main():
    parser=argparse.ArgumentParser(description="Standalone generated affine-WMC controls")
    parser.add_argument("gpmc",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--gpmc-sha256",default=GPMC_SHA)
    args=parser.parse_args()
    exe=args.gpmc.resolve(strict=True)
    if sha(exe)!=args.gpmc_sha256: raise SystemExit("GPMC SHA-256 mismatch")
    args.out.mkdir(parents=True,exist_ok=False)
    mix=[("CX",0,j) for j in range(1,13)]
    middle=[]
    for a,b,c in [(1,2,3),(4,5,6),(7,8,9),(10,11,12)]:
        middle += [("S",a),("S",b),("CX",a,b),("SDG",b),("CX",a,b),("CX",c,13)]
    # Fixed-point constraints tie groups through a shared spectator. Two Xs
    # at the cut offset one parity weight without changing hard trace constraints.
    eq=[("S",15),("SDG",15),("CX",2,15),("CX",2,15)]
    cases=[("mixed-16-eq",16,[*mix,*eq,*reversed(mix)],0),
           ("mixed-16-neq",16,[*mix,("X",1),*middle,("X",1),*reversed(mix)],3)]
    out=[]
    for name,n,g,phase in cases:
        rows,terms=lift(n,g);val,stats=count(n,rows,terms,phase)
        truth=gate_truth(n,g,phase)
        assert val==truth==brute(n,rows,terms,phase), (name,val,truth)
        fn=args.out/(name+'.cnf');fn.write_text(lower(n,rows,terms,phase))
        check=call(exe,fn,name);assert check==val,(name,check,val)
        if name.endswith('-eq'):assert val[0]**2+val[1]**2==4**n
        elif name.endswith('-neq'):assert 0<val[0]**2+val[1]**2<4**n
        out.append(dict(case=name,n=n,gate_recipe=g,phase=phase,hard_equations=rows,
                        phase_factors=terms,trace=val,cnf_sha=sha(fn),**stats))
    print(json.dumps(dict(gpmc_sha=sha(exe),cases=out),indent=2))
if __name__=='__main__':main()
