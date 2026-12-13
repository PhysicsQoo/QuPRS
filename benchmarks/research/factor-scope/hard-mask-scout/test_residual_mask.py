import itertools
import unittest
from fractions import Fraction
from residual_mask import restrict_mask

def replay(n, forbidden, cuts):
    """Independent dense oracle: enumerate full rows, then delete invariant axes."""
    free = [i for i in range(n) if i not in cuts]
    rows = []
    for word in range(1 << len(free)):
        values = dict(cuts)
        values.update((i, (word >> j) & 1) for j, i in enumerate(free))
        actual = sum(v << i for i, v in values.items())
        rows.append(None if actual == forbidden else (Fraction(1), Fraction(0)))
    for j in reversed(range(len(free))):
        bit = 1 << j
        if all(rows[i] == rows[i | bit] for i in range(len(rows)) if not i & bit):
            rows = [v for i, v in enumerate(rows) if not i & bit]
            del free[j]
    return tuple(free), rows

class TestMask(unittest.TestCase):
    def test_all_cut_assignments(self):
        checked = 0
        for n in (2, 3):
            for forbidden in range(1 << n):
                for branch in itertools.product((None, 0, 1), repeat=n):
                    cuts = {i:v for i,v in enumerate(branch) if v is not None}
                    scope, mask = restrict_mask(n, forbidden, cuts)
                    dense = [None if i == mask else (Fraction(1), Fraction(0)) for i in range(1 << len(scope))]
                    self.assertEqual((scope, dense), replay(n, forbidden, cuts), (n, forbidden, cuts))
                    checked += 1
        self.assertEqual(checked, 252)

if __name__ == '__main__':
    unittest.main()
