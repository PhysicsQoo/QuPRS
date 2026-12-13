# Bounded exact phase-token memo (Factored research arm)

Apply `compact-phase-memo.patch` from the QuPRS repository root, after
the existing Factored source-helper overlays (including the handoff
patches recorded through `a030190f3169a0a637993bde1ee2105af0d1646b`).
Enable by setting `QUPRS_RESEARCH_COMPACT_PHASE_MEMO=1` with the existing
`research-factored-e2e` feature. The Flat encoder and the default are unchanged.

Successful MPFR decimal token pairs are reused only for identical
losslessly checked source components and working precision in a single
Factored encoding. Radian absence is distinct from explicit zero;
Clifford shortcuts, symbolic input, and oversized components use the
existing evaluator. The 128-entry cap and encoding-local lifetime
bound retained state. The candidate does not substitute binary
weights, change rounding, or relax the WMC count/timeout criteria.

Focused unit tests: `cargo test -p quprs --lib --features research-factored-e2e precise_weight::tests`.
