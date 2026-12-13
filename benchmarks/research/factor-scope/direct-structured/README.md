# Direct structured Prejoin handoff (research overlay)

This replaces integer-clause DIMACS serialization and decoding, not CNF
construction or factor materialization. The structured variant still
validates literals and source limits, converts the original decimal lexemes
into the same exact rationals, and invokes the same Prejoin kernel and MPFR
contraction. No wire format or FFI is required. Existing explicit opt-in
experimental entry points are separate from release builds.

For each variable and polarity the same decimal lexeme denotes the same
rational complex weight. Taking ownership of the same ordered integer clauses
preserves SAT support, free-variable multiplicity, and every weighted product.
The solver uses the original normalization and does not round via binary64.
The canonical generated-text byte cap is checked arithmetically without
allocating a DIMACS string. Timing fields separate structural ingress and
decimal conversion (a subset of ingress), initial factor tables (a subset of
local work), and planner/execution phases. Do not sum nested fields.

1. Build the sibling one-pass overlay on published RaWMoCS 0.5.1.
2. Copy `structured_research.rs` into `src/` and apply
   `git apply --unidiff-zero /path/to/rawmocs-handoff.patch`.
   Copy `structured_handoff.rs` into `tests/` and `direct_handoff.rs` into
   `examples/`; register these in Cargo as a test and example with those names.
3. Run `cargo test --release --locked --test structured_handoff --test one_pass`
   and build the `direct_handoff` example. Run
   `direct_handoff FILE 30 7 paired` against a frozen generated weighted CNF.
   It loads a common fixture before timing, verifies all input tokens, then
   pairs the writer＋single-pass solver with structured validation＋solver.
   It checks the complete signed complex MPFR representation on both arms.
   Independently run original GPMC on unchanged DIMACS for reference.
4. For opt-in circuit-to-verdict replay, start from the existing QuPRS staged
   research snapshot and stage markers (see sibling E2E notes), apply
   `quprs-e2e.patch` with `--unidiff-zero`, and locally patch the Cargo
   `rawmocs` dependency to the overlaid crate. Build
   `dag_corpus_hybrid` with `rawmocs-native,research-factored-e2e`. Use
   `QUPRS_RESEARCH_HANDOFF=text` and `direct` with one fixed encoder, phase
   mode, QASM pair and deadline. Enable the existing E2E stage and metrics
   switches. Set `QUPRS_DIRECT_SHADOW=1` only for a separate last direct run to
   audit original serialization hash; exclude that run from the measured
   direct arm. The verifier expects JSONL with a pin record then paired rows:
   case, arm, round, wall_ns, rss_kib, rc, stdout, stderr. Mark the shadow
   run with round 7. Successful count, route, RR fingerprint, CNF shadow hash
   and final EQ/NEQ are checked separately from time observations.
5. Use these native observations only as a diagnostic. Compare successful
   paired arms under the original six-second budget; GPMC near-zero relative
   HOLD and historical timeouts remain unchanged. No default, CI, or
   acceptance criterion is changed by this isolated overlay.
