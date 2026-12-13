# Preserve helper pivot order with isolated AND predicates
Research-only overlay; apply after the order-preserving XOR overlay. Copy
`and_at_pivot.rs` into the RaWMoCS snapshot's `tests/` directory before testing.
Neither default routes nor resource/precision limits change.

For each complete two-input AND with positive output and signed pins, all
three clause factors and the output weight table keep their original IDs and
logical sizes. Only consume the recipes without allocating those tables if
the original local queue picks the helper and its entire bucket is intact.
The unique satisfying extension selects exactly one original complex weight.
If a parent is selected first, or recipes survive to the global planner,
materialize the same original factors. Counters for successful contraction
and dense fallback are separate.

Run the focused AND and XOR tests on the pinned snapshots. Run
`order_check INPUT 30 7 paired` for a fixed frozen weighted CNF. The four arms
are the existing symbolic-constant baseline, XOR-only, AND-only, and both.
The replay checks full binary MPFR results for completed arms. Run
`RESEARCH_ORDER_WITNESS=1` separately and compare original trace bytes. For
QuPRS end-to-end runs, use `QUPRS_RESEARCH_HANDOFF=symbolic|ordered|and|both`
on the explicit research Prejoin lane. Verify residual and shadow CNF hashes
from a separate untimed run. Preserve independent GPMC and all timeouts or
count-reference HOLDs. Native wall time is not a CodSpeed result.
