# Exact cached Prejoin fill scores (research only)

Apply at the RaWMoCS root after the existing QuPRS Prejoin pair shortlist
overlay (`77772699c3d3190534c45c72a3bd0780a8c084c5`).
Enable `RAWMOCS_RESEARCH_EXACT_FILL_CACHE=1` for this experiment.
The threshold, candidate comparison, resource limits, WMC and default
are unchanged.

All neighbors of an eliminated vertex are invalidated. Also invalidate any
remaining vertex neighboring both endpoints of a newly added edge. Other
vertices have the identical neighbor set and identical adjacency within it;
the cached missing-edge count is then exact. Witness-only operation counts:
`RAWMOCS_RESEARCH_EXACT_FILL_WITNESS=1` (do not use during timing).

`cargo test --release --lib fill_dirty_covers_exact_changes_for_every_five_vertex_graph`
checks every five-vertex simple undirected graph and each possible pivot.
