# Direct bounded packed Prejoin output (research only)

Apply after the ordered-product-cache overlay in QuPRS research commit `183ff27`, with `git apply --unidiff-zero` in the reconstructed RaWMoCS 0.5.1 source.

Set `RAWMOCS_RESEARCH_PACKED_OUTPUT=1` to write eligible Prejoin replay output rows directly as labels plus exact represented MPFR values, instead of allocating each accepted dense output table first. Subsequent operations read the same row indices through the labels. Exact complex values (including signed zero) are authoritative on fingerprint collision; absence is a separate label. The replay order, rounding, planner width and work accounting remain unchanged. Width/size, precision, live-pack count and headroom guards bound the experiment; they do not certify RSS. At the unique-value cap or an unsupported value, copy the emitted prefix into a dense table and continue with the current scratch result under the original deadline. The candidate is disabled with M1/M2 donor reuse or other factor representation experiments.

Keep `RAWMOCS_RESEARCH_PACKED_WITNESS` unset in Simulation and timing. Enable it independently for committed packed-table, consumption and fallback-prefix counters. Run `cargo test --release --offline --lib factor_prejoin` against the reconstructed source. Compare identical input, route, budget, precision and full signed complex counts; do not score budget-rejected arms. This candidate showed no E2E adoption case and is not a default.

## Follow-on diagnostic

Apply `ordered-row-recipe-scout.patch` after the PackedOutput overlay. On dense binary Prejoin replay, `RAWMOCS_RESEARCH_ROW_RECIPE_SCOUT=1` scans bounded output scopes. It interns exact finite input values and counts the ordered pair of branch-product recipes, with a distinct marker for each absent branch. It makes no changes to arithmetic or factor storage. Different recipes may yield identical results: this is a conservative opportunity count, not verified savings. Do not combine this flag with either the timing run or PackedOutput.
