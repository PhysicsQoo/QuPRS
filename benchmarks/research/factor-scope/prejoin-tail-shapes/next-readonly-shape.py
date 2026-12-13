"""Exact structural audit; no solver route or performance claims."""
from fractions import Fraction
from itertools import product
from random import Random

def reduced_projection(values, n, cuts):
    fixed = sum(value << bit for bit, value in cuts.items())
    fixed_mask = sum(1 << bit for bit in cuts)
    free = tuple(bit for bit in range(n) if bit not in cuts)
    relevant = tuple(bit for bit in free if any(
        values[row] != values[row | (1 << bit)]
        for row in range(1 << n)
        if row & fixed_mask == fixed and not (row & (1 << bit))
    ))
    return relevant, 1 << len(relevant), values[fixed] if not relevant else None

def dense_oracle(values, n, cuts):
    active = [i for i in range(n) if i not in cuts]
    selected = [v for row, v in enumerate(values) if all((row >> b) & 1 == x for b,x in cuts.items())]
    for j in reversed(range(len(active))):
        bit = 1 << j
        if all(selected[row] == selected[row | bit] for row in range(len(selected)) if not row & bit):
            selected = [v for row,v in enumerate(selected) if not row & bit]
            del active[j]
    return tuple(active), len(selected), selected[0] if not active else None

if __name__ == '__main__':
    rng = Random(20261214)
    values_set = (None, (Fraction(0),Fraction(0)), (Fraction(1),Fraction(0)), (Fraction(-2,3),Fraction(5,7)))
    count = 0
    for n in range(1,7):
        for case in range(30):
            relevant = rng.randrange(1 << n)
            base = rng.choices(values_set, k=1 << n)
            values = [base[row & relevant] for row in range(1 << n)]
            for pattern in product((None,0,1), repeat=n):
                cuts = {b:x for b,x in enumerate(pattern) if x is not None}
                assert reduced_projection(values,n,cuts) == dense_oracle(values,n,cuts), (n,case,pattern)
                count += 1
    print(f"{count} exact signed-weight controls")
