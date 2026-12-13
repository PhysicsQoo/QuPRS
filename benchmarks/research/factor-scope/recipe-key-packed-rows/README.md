# Recipe-keyed Prejoin output tables (research overlay)

Apply the RaWMoCS 0.5.1 research overlays through signed QuPRS commit
`3b52593a07f2fef6466bfa00495d691a502688f5`, then apply the patch here with
`git apply --unidiff-zero`.

Set `RAWMOCS_RESEARCH_RECIPE_PACK=1` to test producing a packed output
directly from exact ordered operand identities. This is a separate arm
from `RAWMOCS_RESEARCH_ROW_RESULT=1` (compute once, dense output) and
`RAWMOCS_RESEARCH_PACKED_OUTPUT=1` (pack by exact numeric output).
A packed input supplies existing side-local identifiers; a small dense
input can be labeled from its finite values. Support and branch order are
preserved. Different recipes are allowed to encode the same numeric result
under separate IDs. Packing is bounded and not assumed to improve the
planner or admit a wider problem.

On capacity refusal, restore the completed prefix and finish dense with the
original deadline. A nonfinite evaluated row is handed to the dense path
once; it is not reused as an identifier. Use `RAWMOCS_RESEARCH_RECIPE_PACK_WITNESS=1`
and `RAWMOCS_RESEARCH_PACKED_WITNESS=1` to report output and consumption
separately from performance runs. Default behavior is unchanged.
