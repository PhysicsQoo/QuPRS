# Sequential partition of the Prejoin factor frontier

Research only. This overlay uses the exact-weight parser from the sibling
`one-pass` study. It splits the remaining factor scopes **after** exact local
elimination. It does not reduce original CNF parsing, local factor allocation,
or exact local arithmetic. The connected arm runs the original planner.
The experiment is isolated from General/Auto and all shipping options.

An exact complex WMC over disjoint blocks is the product of their sums by
distributivity (each factor belongs to one block). Unconstrained weighted
variables contribute the sum of both literal weights; free unit-weight
variables contribute 2. Every aux extension remains an assignment; no
projection or existential removal is performed. A global scalar/normalizer
belongs outside the product once. SAT is the conjunction of per-block support;
a satisfiable zero complex count caused by cancellation is **not** UNSAT.
The MPFR implementation rounds per part and at combination; it is not a new
exact arithmetic certificate. Keep the original numerical thresholds.

## Reproduction

1. Follow sibling `one-pass` README to overlay the pinned published
   crate into a standalone directory, including its example and test targets.
2. Apply `git apply --unidiff-zero /path/to/component-frontier.patch` in
   that directory. Add `components_research.rs` under tests and a `[[test]]`
   target of that name and path.
3. Run `cargo test --release --locked --test components_research --test one_pass`
   and `cargo build --release --locked --example one_pass`.
4. `RESEARCH_INPUT=/abs/fixed.cnf cargo test --release --locked --lib research_frontier_census -- --nocapture`
   provides a diagnostic of the original factor frontier; it is not a timing
   comparison or an ordinary test target.
5. On Linux run `python compare_components.py BIN WHOLE [PARTS ...] --repeat 7`.
   With `--splitter split_cnf.py` the additional external arm creates the
   external inputs from WHOLE under the same six-second arm budget. Only use
   the splitter on valid weighted-DIMACS; it is not a validator or a format
   adapter for arbitrary projected inputs.
6. Inspect with `python summarize.py RECEIPT.jsonl`. Wall/child RSS are
   native pilot observations; table cells are a logical model, not allocator
   bytes. Counter visits are solver telemetry. Fixed CNF-to-count is not
   circuit-to-verdict speed. Retain timeouts and never compute a ratio from an
   incomplete pair. Compare GPMC unchanged at the same requested precision.
