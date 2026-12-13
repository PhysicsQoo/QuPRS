import unittest
from itertools import product
from affine_lower import lower

def wmc(text):
    clauses=[]; weight={}; n=0
    for l in text.splitlines():
        t=l.split()
        if t[:2]==['p','cnf']:n=int(t[2])
        elif t[:3]==['c','p','weight']:weight[int(t[3])]=complex(int(t[4]),int(t[5]))
        elif t and t[0]!='c':clauses.append(list(map(int,t[:-1])))
    acc=0j
    for bits in product((False,True),repeat=n):
        if not all(any(bits[abs(lit)-1]==(lit>0) for lit in c) for c in clauses):continue
        z=1+0j
        for v,b in enumerate(bits,1):z*=weight.get(v if b else -v,1)
        acc+=z
    return acc

def eq(s,b):
    return [tuple(-v if val>>i&1 else v for i,v in enumerate(s)) for val in range(1<<len(s)) if val.bit_count()%2!=b]

def cnf(n,cs,weights):
    return '\n'.join([f'p cnf {n} {len(cs)}','c t wmc',*(f'c p weight {v} {r} {i} 0' for v,r,i in weights),*(' '.join(map(str,c+(0,))) for c in cs)])+'\n'

class ProjectionTest(unittest.TestCase):
    def test_weighted_boundary_and_overlap(self):
        for rhs in product((0,1),repeat=3):
            q=cnf(6,eq([1,2,3],rhs[0])+eq([2,3,4],rhs[1])+eq([4,5,6],rhs[2])+[(1,5)],[(1,-3,1),(-3,0,2),(5,2,0),(-6,-1,0)])
            got,meta=lower(q)
            self.assertGreater(sum(g['rank'] for g in meta['groups']),0)
            self.assertEqual(wmc(q),wmc(got))
    def test_free_hidden_and_neutral_id(self):
        q=cnf(4,eq([1,2,3],0),[(1,1,2),(-1,2,3)])
        got,meta=lower(q)
        self.assertEqual(meta['groups'][0]['free'],1)
        self.assertEqual(wmc(q),wmc(got))
        self.assertEqual(wmc(q),12+20j)
    def test_incomplete_packet_stays(self):
        q=cnf(3,eq([1,2,3],0)[:-1],[(1,1,2)])
        self.assertEqual(lower(q)[0],q)
    def test_unsupported_projection_metadata(self):
        with self.assertRaises(ValueError):
            lower(cnf(3,eq([1,2,3],0),[])+'c p show 1 0\n')
    def test_inconsistent_unit_stays(self):
        q=cnf(3,[(1,),(-1,)]+eq([1,2,3],0),[(1,1,2)])
        self.assertEqual(lower(q)[0],q)
if __name__=='__main__':unittest.main()
