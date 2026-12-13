# Fixed-order intermediate factor diagnostics
Apply `intermediate-shape-scout.patch` with `git apply --unidiff-zero` to the RaWMoCS overlay reconstructed through QuPRS research commit `e9d1611`.

These independent diagnostics never replace the dense solver:
- `RAWMOCS_RESEARCH_OUTPUT_SHAPE_SCOUT=1` checks completed tables with at least 32 cells for structural absence and exactly redundant axes, without collapsing signed zeros.
- `RAWMOCS_RESEARCH_VALUE_CARDINALITY_SCOUT=1` counts distinct exact represented finite complex values in completed tables with at least 1,024 cells.
- `RAWMOCS_RESEARCH_LABEL_RECIPE_SCOUT=1` examines large two-factor operations before replay, using borrowed MPFR total-order equality to assign labels. It counts supported branches, complete nonzero/nonidentity products, distinct ordered label pairs, and cells walked to build labels. Order, factor contents and precision remain untouched.

Keep all three unset for any performance run. Output is diagnostic work or an opportunity bound, not memory usage, eliminated work, or speedup. Nonfinite candidates must use the reference path. The existing QuPRS harness can check bit-identical count and plan/order witnesses with the original flags unset and with diagnostics enabled.
