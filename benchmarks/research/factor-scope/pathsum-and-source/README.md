# Ordered AND recipes from the Factored encoder

Apply to the existing `and-at-pivot` snapshots with
`git apply --unidiff-zero`. Copy `and_recipe_source.rs` into the RaWMoCS
snapshot's `tests/` directory and run the AND source, AND pivot and XOR
pivot test targets before building the QuPRS corpus example.

The research-only `and-source` handoff emits one record for an encountered
binary AND. Three empty, non-allocating literal vectors reserve the original
clause ordinals. The record can provide all three ordered literal slices
from fixed-size values, keeping original clause counts and budgets. For
uncollapsible factors (including a parent-first pivot), the solver sees
exactly the same literals and materializes the numeric factors as before.
The isolated weighted-helper contraction remains the existing ordered
pivot experiment. This does not omit full weighted CNF semantics, extend
parity support, change the default route, or touch product branches.

Build the QuPRS corpus runner with `rawmocs-native,research-factored-e2e`.
With the same frozen inputs and solver, interleave `QUPRS_RESEARCH_HANDOFF=both`
and `QUPRS_RESEARCH_HANDOFF=and-source`. Use a separate untimed
`QUPRS_DIRECT_SHADOW=1 RESEARCH_ORDER_WITNESS=1` run to reconstruct the original
weighted DIMACS and verify identical hash, original local order and full
solver plan. Compare signed complex results at the original precision.
Diagnostic source counters count avoided literal-vector allocations, not
all Rust bytes, RSS, or intermediate numeric factor allocations.
