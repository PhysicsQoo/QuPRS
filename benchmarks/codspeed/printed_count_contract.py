"""Representation-level diagnostics for distinct solver print contracts.

Intervals are the half-unit of each *printed* component, not bounds on
solver arithmetic, input errors, or source equivalence. Never promote an
interval overlap to equal working precision or a correctness certificate.
"""
from fractions import Fraction


def compare_print_intervals(reference, candidate):
    g, a = ([Fraction(x) for x in d["values"]] for d in (reference, candidate))
    gw, aw = ([Fraction(x) for x in d["half_units"]] for d in (reference, candidate))
    assert len(g) == len(a) == len(gw) == len(aw) == 2
    assert all(w >= 0 for w in gw + aw)
    gaps = [abs(x-y) for x, y in zip(g, a)]
    limits = [x+y for x, y in zip(gw, aw)]
    scale = max(Fraction(1), *(abs(x) for x in g+a))
    overlap = [gap <= limit for gap, limit in zip(gaps, limits)]
    receipt = {
        "status": "PRINT_INTERVAL_OVERLAP" if all(overlap) else "PRINT_INTERVAL_DISJOINT",
        "component_overlap": overlap,
        "absolute_component_gaps": [str(x) for x in gaps],
        "summed_print_half_units": [str(x) for x in limits],
        "max_relative_or_absolute_gap": str(max(gaps)/scale),
        "max_relative_or_absolute_print_half_unit": str(max(limits)/scale),
        "arithmetic_certified": False,
        "matched_working_precision": False,
    }
    assert all(overlap), receipt
    return receipt
