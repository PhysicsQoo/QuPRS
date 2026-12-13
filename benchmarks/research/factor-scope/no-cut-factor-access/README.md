# No-cut Prejoin factor access (research only)

Start from the overlay base in QuPRS research commit c109e6c. Apply `borrowed-plan.patch` then `owned-frontier.patch` with `git apply --unidiff-zero`.

- `RAWMOCS_RESEARCH_BORROWED_PLAN=1`: for the empty cut set only, select the same invariant axes without making an owned copy of the full rational table. The constant-cell scalar fold remains exact. Non-empty cut candidates retain the earlier route.
- `RAWMOCS_RESEARCH_OWNED_FRONTIER=1`: take ownership of the existing factors before restriction only when the selected plan has one leaf and no cuts. Nonempty cut plans still copy their restricted factors.
- `RESEARCH_ORDER_WITNESS=1`: enables counters for input table cells skipped, not physical bytes. Logical work, width and peak guards remain unchanged.

Targeted tests: `cargo test --lib borrowed_plan_shape_matches_exact_dense_reduction` and `cargo test --lib owned_no_cut_handoff_matches_cloning_and_reuses_surviving_storage`.
