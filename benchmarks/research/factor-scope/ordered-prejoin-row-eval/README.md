# Ordered Prejoin row evaluation (research overlay)

This is a default-off experiment for the existing RaWMoCS 0.5.1 Prejoin
research overlay. Apply the overlays through QuPRS commit
`8557d3c50f6fc200a37769cbb53438be773ce709` first, including
`packed-prejoin-output.patch` then `ordered-row-recipe-scout.patch`. Apply
`ordered-row-eval.patch` next using `git apply --unidiff-zero`.

`RAWMOCS_RESEARCH_ROW_RESULT=1` enables an operation-local memo on eligible
binary Prejoin outputs. The output stays dense; a hit copies a previously
emitted result rather than re-evaluating the exact same ordered operands.
Inputs are labeled by exact finite MPFR values (signed zeros are distinct).
Support, branch order, and left/right operand order are part of the key.
No addition is reassociated. Admission, plan, precision and deadlines remain
unchanged. With insufficient plan headroom, incompatible storage/reuse modes,
nonfinite inputs, or out-of-range tables, use the existing path. Saturation
stops memo use within that particular operation, without restarting it.
`RAWMOCS_RESEARCH_ROW_RESULT_WITNESS=1` reports hits and skipped branch/sum
evaluations. Witness counters are not benchmark results; skipped branch
evaluations are not necessarily full complex multiplications.

Run the targeted test suite with
`cargo test --release --lib factor_prejoin`. Compare baseline and candidate
using the same binary, input, precision, resource budget and pinned reference
solver. Do not infer an E2E speedup from skipped operations alone.
