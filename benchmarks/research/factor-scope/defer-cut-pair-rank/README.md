# Delay unused Prejoin pair ranking (research only)

Apply this patch from the RaWMoCS root after the QuPRS research
overlays through `a030190f3169a0a637993bde1ee2105af0d1646b`.
Use `RAWMOCS_RESEARCH_DEFER_CUT_PAIR_RANK=1` for the candidate.
Default behavior is unchanged.

Zero- and one-cut candidates have no dependency on the ordered
two-cut shortlist. The candidate constructs that shortlist only
when neither earlier arm admits a plan. It uses the original
ranking, reversal policies, cut candidates, precision and deadline.
This is not a new pivot ordering or an experimental width limit.

The signed-count control forces two cuts, verifies all four
leaves, and compares emitted plan operations and cost with eager
ranking:
`cargo test --release --lib defer_cut_pair_preserves_two_cut_plan_and_signed_count`.
