# Prejoin residual planning shapes (research only)

Apply `prejoin-tail-shapes.patch` using `git apply --unidiff-zero` after the virtual-hard and hard-mask-scout overlays (research commit 9870c4f). The opt-in `RAWMOCS_RESEARCH_TAIL_SHAPES=1` is effective only for ordinary virtual binary and ternary hard clauses reaching the residual. It skips cloning their rational cells when planning, not their initial residual construction or selected-plan execution. Logical cell limits and arithmetic order are unchanged.

Run `cargo test --lib hard_tail_shapes_match_dense_restriction_and_preserve_scalar` in the patched solver. `RESEARCH_ORDER_WITNESS=1` enables the skipped-cell diagnostic. It counts logical cells, not physical bytes or a timing measurement. `python3 next-readonly-shape.py` runs a separate out-of-solver exact validation; it does not endorse a new runtime route.
