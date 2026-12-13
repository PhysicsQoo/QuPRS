"""Independent dense gate evolution for small QASM circuits, using decimal angles."""
import argparse,ast,hashlib,json,operator,re
from pathlib import Path
import mpmath as mp

def value(text):
    def walk(node):
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)) and not isinstance(node.value,bool):
            return mp.mpf(ast.get_source_segment(text,node))
        if isinstance(node,ast.Name) and node.id=='pi':return +mp.pi
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            return -walk(node.operand) if isinstance(node.op,ast.USub) else walk(node.operand)
        funcs={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
        if isinstance(node,ast.BinOp) and type(node.op) in funcs:
            return funcs[type(node.op)](walk(node.left),walk(node.right))
        raise ValueError(ast.dump(node))
    return walk(ast.parse(text.strip(),mode='eval').body) if text==text.strip() else value(text.strip())

def matrix(path):
    lines=[]; offset={}; n=0
    for l in path.read_text().splitlines():
        l=l.split('//',1)[0].strip()
        if not l or l.startswith(('OPENQASM','include')): continue
        m=re.fullmatch(r'qreg (\w+)\[(\d+)\];',l)
        if m: offset[m[1]]=n; n+=int(m[2])
        else:lines.append(l)
    if not 0<n<=8:raise ValueError('dense reference is limited to eight qubits')
    N=1<<n
    z=mp.mpc(0); unit=mp.mpc(1)
    rows=[[unit if c==r else z for c in range(N)] for r in range(N)]
    j=mp.j
    for l in lines:
        m=re.fullmatch(r'(\w+)(?:\(([^)]*)\))?\s+(.+);',l)
        if not m:raise ValueError(l)
        gate,arg,reg=m.groups()
        bits=[offset[k]+int(v) for k,v in re.findall(r'(\w+)\[(\d+)\]',reg)]
        if gate=='cx':
            control,target=bits
            rows=[rows[r^((1<<target) if r&(1<<control) else 0)] for r in range(N)]
            continue
        if gate=='x':
            rows=[rows[r^(1<<bits[0])] for r in range(N)]
            continue
        if len(bits)!=1:raise ValueError(l)
        bm=1<<bits[0]
        args=[value(x) for x in arg.split(',')] if arg else []
        if gate=='rz':
            a=mp.exp(-j*args[0]/2);b=mp.conj(a)
            for r in range(N):
                c=b if r&bm else a
                rows[r]=[c*x for x in rows[r]]
            continue
        if gate in ('rx','ry'):
            a=mp.cos(args[0]/2); b=mp.sin(args[0]/2)
            op=(a,-j*b,-j*b,a) if gate=='rx' else (a,-b,b,a)
        elif gate=='h':
            s=1/mp.sqrt(2);op=(s,s,s,-s)
        elif gate=='y':op=(0,-j,j,0)
        elif gate=='u3':
            h,p,t=args;co=mp.cos(h/2);si=mp.sin(h/2)
            op=(co,-mp.exp(j*t)*si,mp.exp(j*p)*si,mp.exp(j*(p+t))*co)
        else:raise ValueError(l)
        a,b,c,d=op
        for r in range(N):
            if r&bm:continue
            s=r|bm; u=rows[r];v=rows[s]
            rows[r]=[a*x+b*y for x,y in zip(u,v)]
            rows[s]=[c*x+d*y for x,y in zip(u,v)]
    return rows

def coherence(a,b):
    n=len(a);return mp.fsum(mp.conj(x)*y for A,B in zip(a,b) for x,y in zip(A,B))/n

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('left',type=Path);p.add_argument('right',type=Path);p.add_argument('digits',type=int)
    a=p.parse_args()
    with mp.workdps(a.digits):
        M,N=matrix(a.left),matrix(a.right)
        amp=coherence(M,N)
        norm=max(abs(coherence(M,M)-1),abs(coherence(N,N)-1))
        print(json.dumps(dict(dps=a.digits,real=mp.nstr(amp.real,a.digits),imag=mp.nstr(amp.imag,a.digits),
           norm_residual=mp.nstr(norm,a.digits),left_sha=hashlib.sha256(a.left.read_bytes()).hexdigest(),
           right_sha=hashlib.sha256(a.right.read_bytes()).hexdigest())))
