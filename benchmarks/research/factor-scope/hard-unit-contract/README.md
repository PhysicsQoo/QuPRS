# Tagged hard-clause identity contraction (research only)

Apply `hard-unit.patch` with `git apply --unidiff-zero` to the RaWMoCS research overlay reconstructed through QuPRS commit `3f1f2a7`. Use the existing `and-xor-source` handoff and virtual hard-clause toggle, then compare `RAWMOCS_RESEARCH_HARD_UNIT=1` against it unset with the same encoder, input, deadline and solver settings. The solver, plan and width/work/peak gates are unchanged. `RESEARCH_ORDER_WITNESS=1` records bypassed exact-rational identity calls, not avoided full complex multiplies. Keep it off for instruction profiles.

A tagged clause contributes structural absence on exactly one assignment, otherwise the multiplicative identity. Every live rational accumulator already satisfies the original bit-cap invariant. This shortcut neither evaluates a later operand early nor substitutes numerical zero for absence. All weighted operands and both sum-out branches retain the original order and multiplicity.

Run `cargo test --release --lib factor_prejoin` on the overlay. Run `python3 verify.py RECEIPT.jsonl` on the existing QuPRS E2E receipt format with `baseline` and `hard-unit` arms.
