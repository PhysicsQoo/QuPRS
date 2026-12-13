import unittest
from collections import Counter
from structural_lookahead import build, feature, delta_state, baseline, mask, initial, advance
class LookaheadTest(unittest.TestCase):
    def test_triangle_fill_and_repeated_factor(self):
        s=Counter({mask((1,2)):2,mask((1,3)):1,mask((3,4)):1})
        g=build(s); f=feature(g,1)
        self.assertEqual(baseline(g,1),(2,1,3))
        self.assertEqual((f['next_min_neighbor_width'],f['next_peak_neighbor_width']),(1,2))
        self.assertEqual(f['overlap_work'],1)
        self.assertEqual(f['net_cells'],-8)
        self.assertEqual(delta_state(s,1),Counter({mask((2,3)):1,mask((3,4)):1}))
    def test_deficit_reconstructs_multiset_and_joins(self):
        a,b,c=map(mask,[(1,2),(1,3),(2,3)])
        ops=[(None,mask((1,2,3)),(a,b)),(1,c,(mask((1,2,3)),a)),(2,mask((3,)),(c,)),(3,0,(mask((3,)),))]
        s=initial(ops)
        self.assertEqual(s,Counter({a:2,b:1}))
        self.assertEqual(advance(s,ops[:2]),delta_state(s,1))
    def test_equal_basic_score_can_differ_in_next_degree(self):
        s=Counter(mask(f) for f in [(1,2),(1,3),(2,4),(3,5),(5,6),(6,7)])
        g=build(s)
        self.assertEqual(baseline(g,1),baseline(g,6))
        self.assertNotEqual(feature(g,1)['next_min_neighbor_width'],feature(g,6)['next_min_neighbor_width'])
if __name__=='__main__':unittest.main()
