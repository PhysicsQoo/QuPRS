# Source XOR group bypass (research only)

Apply the RaWMoCS overlay after source-xor with `git apply --unidiff-zero`.
In QuPRS's existing Factored `and-xor-source` lane, set
`RAWMOCS_RESEARCH_XOR_SOURCE_GROUPS=1` to run the candidate; unset it for the
control. This changes only the research Prejoin recognizer. All hard incidences
and original row ordinals are retained before candidate eligibility is decided.
Run the and_recipe_source, and_at_pivot and xor_at_pivot Rust tests with both modes.

The fixed-input shadow comparison must match weighted DIMACS SHA, full signed
complex count, residual hash, solver route, pivot witnesses and fallback
counts. Original DIMACS + GPMC remains the independent count reference.
`XOR_SOURCE_GROUP` diagnostics are emitted only with
`RESEARCH_ORDER_WITNESS=1`. Cumulative bypassed rows are not factor tables,
and short native walltime is not formal performance acceptance.
