# Structured source ingress research overlays

Use the RaWMoCS 0.5.1 research overlays through QuPRS
`16b9b6e4fbf44916d02786b631c2f2d4142b124a` as the base. Apply
`weight-token-memo.patch` followed by `helper-byte-fold-after-token.patch` at
the RaWMoCS root (standard `git apply`). Settings are independent:

- `RAWMOCS_RESEARCH_EXACT_TOKENS=constants` avoids generic parse of canonical
  `0.0` / `1.0`; `memo` additionally caches validated bounded exact decimal
  spellings. Repeated tokens are not parsed again and literals initialized to
  the default weight remain unchanged. No binary64 intermediate or broader
  decimal grammar. Per-record source byte, duplicate, bounds and cancellation
  checks still run.
- `RAWMOCS_RESEARCH_FOLD_HELPER_BYTES=1` counts already-validated AND/XOR
  source recipe bytes closed-form without reconstructing each logical clause
  for this particular ingress pass. Counts, source limits, downstream logical
  clauses, precision and planned elimination are unchanged. Independent
  canonical serialization check: `python verify-helper-byte-formula.py`.
- Optional `source-helper-witness.patch` applies at the QuPRS root only.
  `QUPRS_RESEARCH_SOURCE_HELPER_WITNESS=1` emits source clause ordinals and
  helper roles for outside-of-timing audits. It does not change solver intake.

Use the same binary and same input for baseline/candidate measurements.
Instruments `RAWMOCS_RESEARCH_EXACT_TOKENS_WITNESS=1` and
`RAWMOCS_RESEARCH_FOLD_HELPER_BYTES_WITNESS=1` are diagnostic-only.
These patches do not enable new defaults or bypass WMC.
