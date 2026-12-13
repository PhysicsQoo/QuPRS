# Hard-mask diagnostics (research only)

Apply `hard-mask-scout.patch` with `git apply --unidiff-zero` on top of the virtual-hard overlay (QuPRS research commit 1fff84bc). The patch observes ordinary virtual hard-clause buckets with existing order-witness mode; it does not change solving, operations, or budgets. `dense_cells` is a logical value count, not allocated bytes. It excludes mixed and weighted buckets.

`python3 test_residual_mask.py` checks the separate residual-clause restriction model against independent dense enumeration. This model is not a solver route.
