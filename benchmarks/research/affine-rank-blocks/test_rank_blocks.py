import random,unittest
from rank_blocks import count,Capacity
P=((1,0),(0,1),(-1,0),(0,-1))
def brute(n,rows,ph,phase=0):
    acc=[0,0]
    for x in range(1<<n):
        b=lambda m:(x&m).bit_count()%2
        if all(b(m)==rhs for m,rhs in rows):
            z=P[(phase+sum((b(m)^k)*a for m,k,a in ph))%4]
            acc[0]+=z[0];acc[1]+=z[1]
    return tuple(acc)

class RankBlocks(unittest.TestCase):
    def test_mixed_linear_coordinates(self):
        p=[(3,0,1),(5,1,3),(6,0,2),(8,0,1)]
        v,stats=count(5,[],p,phase=3)
        self.assertEqual(v,brute(5,[],p,3))
        self.assertEqual(stats['blocks'],[1,2])
        self.assertEqual(stats['multiplicity'],4)
    def test_inconsistent_and_capacity(self):
        self.assertEqual(count(3,[(6,0),(6,1)],[])[0],(0,0))
        with self.assertRaises(Capacity):count(3,[],[(1,0,1),(2,0,1),(3,0,1)],max_rank=1)
        self.assertEqual(count(40,[],[])[0],(1<<40,0))
        with self.assertRaises(ValueError):count(2,[],[(4,0,1)])
    def test_exact_against_independent_enumerator(self):
        r=random.Random(11621)
        for _ in range(256):
            n=r.randrange(1,9)
            eq=[(r.randrange(1<<n),r.randrange(2)) for _ in range(r.randrange(n+1))]
            ph=[(r.randrange(1<<n),r.randrange(2),r.randrange(-3,4)) for _ in range(r.randrange(2*n+1))]
            g=r.randrange(4)
            self.assertEqual(count(n,eq,ph,g)[0],brute(n,eq,ph,g))
