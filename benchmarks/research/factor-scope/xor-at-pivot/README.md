# Order-preserving isolated XOR contraction (research only)

The original local queue, stable factor IDs, adjacency, width caps and
logical cell/work budgets are retained. Only five table allocations are
removed if the original chosen pivot is a fully isolated weighted helper
with its original four parity predicates and literal-weight table intact.
At this pivot the exact output is the same four complex entries: the unique
helper satisfying its parity relation selects its original weight. The two
surviving variable IDs and the result factor ID are unchanged. If a parent
uses a pending table first, the original data are reconstructed before
arithmetic. Unconsumed recipes are restored before global planning. A
fallback table must not be counted as avoided work. No router or release
option is introduced; no finite-precision or timing guard is relaxed.

1. Build the sibling symbolic-generation snapshot on top of the direct
   handoff and pinned RaWMoCS sources. Apply both order overlays with
   `git apply --unidiff-zero` to the indicated RaWMoCS and QuPRS snapshots.
   Register `xor_at_pivot.rs` in tests; register `order_check.rs` and
   `allocation_research.rs` in examples (substitute the latter if already
   registered).
2. Run `cargo test --release --locked --test xor_at_pivot --test symbolic_xor
   --test symbolic_constant`. Then use `order_check INPUT 30 7 paired`.
   It interleaves original symbolic, ordered, and eager XOR on the same CNF.
   Only the ordered arm must give the original full signed MPFR output.
   Keep the original six-second wall limit. Retain original GPMC on
   untouched DIMACS, including existing near-zero HOLDs and timeouts.
3. In non-timing replay set `RESEARCH_ORDER_WITNESS=1` to emit local pivot
   and downstream plan traces; compare baseline and ordered stderr bytes.
   The separate allocator probe counts Rust and GMP alloc/realloc requests,
   not peak memory or elapsed time. Use no hooks and no witnesses in timed
   comparisons.
4. On the staged QuPRS replay, opt in with `QUPRS_RESEARCH_HANDOFF=ordered`
   vs `symbolic`. Use the same input, RR, phase mode, encoder and explicit
   Prejoin path; produce a separate shadow hash for both at the end. The
   verifier checks route, exact normalized count inputs and verdict before
   displaying native observations. These are not CodSpeed acceptance.
5. The additional small exact oracles scout three-input parity, two-step
   chains, signed outputs, and whether existing AND helpers reach their
   original pivot before any parent. They are not evidence of those paths'
   E2E performance.
