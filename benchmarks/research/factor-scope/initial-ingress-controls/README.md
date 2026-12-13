# Exact initial coefficient conversion and hard-input support controls

Apply at the RaWMoCS root after the QuPRS research overlays pinned at
`b97da26586610a4c48031b3e68f0aa595fba082b`, in this order:

1. `exact-small-integer-input.patch` with the optional
   `RAWMOCS_RESEARCH_EXACT_INTEGER_INGRESS=1`. A denominator-one rational
   with a losslessly representable i32 numerator uses the exact integer
   conversion at the same MPFR precision. All other values take the
   original rational path. No floating-point intermediate.
2. `hard-input-only-packed.patch` with the separate
   `RAWMOCS_RESEARCH_PACKED_HARD_INPUT=1`. Share one initial MPFR value
   for strict 1+0i entries, with structural absence represented by the
   existing row dictionary's absence sentinel. Numeric zero is not
   absence. Only initial scopes are admitted, under a fixed 1024-row
   cap and existing dense-plan headroom. The output dictionary remains
   independently disabled. Set `RAWMOCS_RESEARCH_PACKED_HARD_INPUT_WITNESS=1`
   for a diagnostic count outside timing.

The two candidate flags are default-off. Preserve the original WMC,
precision, logical dense live accounting, execution plan and resource
limits. These controls do not recommend a product default. Focused:
`cargo test --release --lib factor_prejoin::tests`.
