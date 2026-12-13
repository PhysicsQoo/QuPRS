"""Small exact oracle for affine equations and fourth-root phase weights."""
ROOT=((1,0),(0,1),(-1,0),(0,-1))
class Capacity(ValueError):pass
def mul(x,y):
    a,b=x;c,d=y
    return a*c-b*d,a*d+b*c

def count(n,rows,terms,phase=0,*,max_rank=19,max_states=1<<19):
    rows=list(rows);terms=list(terms)
    if n<0 or any(not (0<=m<1<<n and b in (0,1)) for m,b,*_ in rows+terms):
        raise ValueError("invalid affine mask or bit")
    # Work in the quotient of linear forms modulo the hard equations.
    piv={}
    def reduce_eq(m,b):
        for j in sorted(piv,reverse=True):
            if m>>j&1:
                q,r=piv[j];m^=q;b^=r
        return m,b
    for m,b in rows:
        m,b=reduce_eq(m,b)
        if m:piv[m.bit_length()-1]=(m,b)
        elif b:return (0,0),dict(inconsistent=True)
    phase_terms={}
    for m,b,k in terms:
        m,b=reduce_eq(m,b)
        if b:phase+=k;k=-k
        if m:phase_terms[m]=(phase_terms.get(m,0)+k)%4
    # Independent linear forms are uniformly distributed. Track coordinates
    # in the original independent generators, not in elimination row masks.
    basis={}; factors=[]
    for m,k in sorted(phase_terms.items()):
        if not k:continue
        q=m;co=0
        while q and q.bit_length()-1 in basis:
            y,c=basis[q.bit_length()-1];q^=y;co^=c
        if q:
            fresh=1<<len(basis)
            basis[q.bit_length()-1]=(q,co^fresh)
            co=fresh
        factors.append((co,k))
    parent=list(range(len(basis)))
    def root(j):
        while j!=parent[j]:
            parent[j]=parent[parent[j]];j=parent[j]
        return j
    def indices(m):
        while m:
            low=m&-m;yield low.bit_length()-1;m^=low
    for m,k in factors:
        a,*rest=indices(m)
        for b in rest:parent[root(b)]=root(a)
    groups={}
    for j in range(len(parent)):groups.setdefault(root(j),[]).append(j)
    sizes=sorted(map(len,groups.values()))
    work=sum(1<<k for k in sizes)
    if max(sizes,default=0)>max_rank or work>max_states:raise Capacity((sizes,work))
    locals_={r:[] for r in groups}
    positions={j:t for g in groups.values() for t,j in enumerate(g)}
    for m,k in factors:
        js=list(indices(m))
        locals_[root(js[0])].append((sum(1<<positions[j] for j in js),k))
    result=ROOT[phase%4]
    for r,g in groups.items():
        a=b=0
        for x in range(1<<len(g)):
            u,v=ROOT[sum(((x&m).bit_count()&1)*k for m,k in locals_[r])%4]
            a+=u;b+=v
        result=mul(result,(a,b))
    lift=1<<(n-len(piv)-len(basis))
    return (result[0]*lift,result[1]*lift),dict(
        hard_rank=len(piv),phase_rank=len(basis),blocks=sizes,
        multiplicity=lift,visited=work,nonzero_phase_factors=len(factors))
