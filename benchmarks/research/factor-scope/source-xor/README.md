# Source-side literal storage for ordered XOR helpers

Apply after the neutral-xor-filter overlays with git apply --unidiff-zero.
Run the existing and_recipe_source, and_at_pivot and xor_at_pivot test suites.

The optional and-xor-source Factored lane emits a source recipe for a
two-input XOR with distinct signed pins and an existing fresh output.
It retains the original four clause ordinals. Native Prejoin regenerates
each row as a stack value, rejecting overlaps or invalid source metadata.
The ordinary weighted/isolated admission, parity check, original pivot,
and parent-first fallback remain unchanged. No CNF constraints are
removed and no symbolic grouping or numerical factor-table saving is
attributed to this literal-storage change.

Compare against and-neutral-xor-filter, with the same RR residual and
the same precision, deadline, shadow weighted DIMACS and fixed pivot
witness. The standard weighted DIMACS lowering remains unchanged for
independent GPMC. Short native walltime is not a performance gate.
