# Shared initial Prejoin planning state (research only)

Apply at the RaWMoCS root after the QuPRS research overlay
`72332465dbb70c1be112f2068b5e18633a3a26e4`.
Enable with `RAWMOCS_RESEARCH_SHARED_PLAN_BASE=1`.

Construct one initial scope graph per fixed cut assignment. Each existing
planning policy receives an independent mutable clone of the same starting
state. Neither the policy loop nor the scoring, pivot, join and threshold
decisions change. This is a small setup-work experiment, not a change to the
published solver or the default.

`cargo test --release --lib factor_prejoin::tests` exercises the existing
planner controls. Use identical fixed CNF/RR inputs and compare complete plan
witnesses and counts when evaluating the opt-in arm.

Optional separate candidate: apply `pair-union-memo.patch` after the base
patch and enable `RAWMOCS_RESEARCH_CACHE_BUCKET_UNIONS=1`. This isolates
exact repeated union-size scoring within a small bucket. Stable experimental
slots represent immutable masks; the original scan and tie-break order stay
the same. No effect is expected outside the admitted bucket range. The
candidate is retained for reproducibility, not proposed as a default.
