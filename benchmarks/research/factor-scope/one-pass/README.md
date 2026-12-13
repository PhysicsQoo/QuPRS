# One-pass exact input for explicit Prejoin (research only)

The legacy entry checks exact decimal grammar, builds the lossy MPFR input
weight table, and then exact Prejoin scans the same CNF again to rebuild
rational literal weights. The candidate retains those exact decimals during
the first pass and consumes them at the existing factor boundary. It does not
change the clauses, universe, SAT support, WMC convention, planner, factor
allocation, or MPFR precision at contraction. Auto/General continue using the
original entry. The experiment is not a typed QuPRS encoder handoff.

For each full satisfying assignment the same literal gets the same complex
rational weight (unspecified literal weights are 1). So all assignment
products, the SAT support, and their exact sum are unchanged. An unconstrained
variable still contributes the sum of its two weights, not a hard-coded 2;
a constrained helper still has exactly the original extensions. The clause,
input-size and local bit caps remain active. Failures are not reclassified or
retried. This is scoped to the published generated WMC grammar and normal
rational/MPFR exponent limits.

Use an isolated copy of the `rawmocs` 0.5.1 source archive, SHA-256
`56cefca6ef80756ea591823c76da7da64703fefcc2e677465bed79529f5b3615`.
Pin a single compiler and lockfile for both arms. Copy `one_pass.rs` to
`examples/one_pass.rs` and `test_one_pass.rs` to `tests/one_pass.rs`; the
published crate disables auto targets, so add the corresponding
`[[example]]` and `[[test]]` entries with name `one_pass` and the paths above.
First run `cargo test --release --locked --test one_pass` to see the missing
experimental entry point. Apply `python one_pass.py /path/to/crate` and repeat
the test. Build `cargo build --release --locked --example one_pass`.

For differential count verification, use `compare.py BINARY GPMC CNF
--normalization-power N [--res RESIDUAL]`. Probe modes are `legacy` and
`once` on the same binary; the harness bounds each invocation to six seconds.
Use the same CNF in unmodified GPMC (`-mode=1`), and treat arithmetic relative
to a near-zero raw count separately from the equivalence decision.
Use a separate CodSpeed Simulation invocation per arm with the same
runner, machine and fixed input; keep native counters separate.
An incomplete arm or unverified count has no speed ratio. This parser-only
replay measures neither CNF generation nor circuit-to-verdict E2E.
