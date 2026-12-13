# Skip weight-neutral scopes in the ordered XOR matcher

Apply both overlays after the shared-incidence research overlay
(`git apply --unidiff-zero` in the corresponding source tree). Compare
`and-neutral-xor-filter` with `and-shared-incidence` in the existing
research factored E2E example. No default changes.

A ternary group without any variable whose two weights differ is ineligible
for this weighted-helper matcher. Only the sign-mask and group-map work is
skipped. All clauses, all incidence counts and original ordinals, and the
ordinary factor path remain. Neutrality is exact complex equality across
the two literal weights, not just an implicit unit weight.

Run and_recipe_source, and_at_pivot, and xor_at_pivot. Compare the complete
complex count, residual, shadow DIMACS hash and untimed plan/pivot witnesses
before interpreting timings. Keep the unchanged GPMC reference on the
same weighted bytes. Short pilot timings are not performance acceptance.
