from itertools import combinations
universe = range(4)
monomials = [m for size in range(3) for m in combinations(universe, size)]
checks = 0
for mask in range(1 << len(monomials)):
    support = [m for j, m in enumerate(monomials) if (mask >> j) & 1]
    used = {v for m in support for v in m}
    for bits in range(1 << len(universe)):
        candidates = [v for v in reversed(universe) if (bits >> v) & 1]
        remaining = set(candidates)
        if remaining:
            for m in support:
                remaining.difference_update(m)
                if not remaining:
                    break
        assert [v for v in candidates if v in remaining] == [
            v for v in candidates if v not in used
        ]
        checks += 1
print(f"{checks} exact ordered comparisons")
