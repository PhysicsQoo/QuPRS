# Virtual hard factors (experimental Prejoin)

Apply after source-xor-group using `git apply --unidiff-zero`. For the
existing `and-xor-source` research lane set
`RAWMOCS_RESEARCH_XOR_SOURCE_GROUPS=1` in both arms and additionally
`RAWMOCS_RESEARCH_VIRTUAL_HARD=1` in the treatment. This is not a default.

Keep distinct-pin binary and ternary hard clauses as 0/1 masks until a
local pivot consumes them. Keep the original row ID, scope, admission cost,
product order and complex arithmetic. Factors surviving the local phase
still materialize before the residual handoff. Hard-mask shortcuts do not
change weights, skip variables, or reinterpret signed zero. Compare exact
complex counts, weighted DIMACS SHA, scope/pivot witnesses and fallback.
Run and_recipe_source, and_at_pivot and xor_at_pivot Rust tests. The
VIRTUAL_HARD diagnostic reports avoided initial tables/cells and residual
fallbacks; a short wall-clock pilot is not formal acceptance.
