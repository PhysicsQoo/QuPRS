# Consumer-side WASM integration research

RaWMoCS owns independent solver correctness and distribution. QuPRS owns source-phase conversion, capture/replay, solver selection, report and Pages. GPMC remains the default and comparison stays in QuPRS.

## Active gate: official v0.5.0 provider

Run the existing manual-only `rawmocs-wasm-integration.yml` on `experiment/rawmocs-integration`. `official_release.py` reuses the exact tagged upstream distribution verifier, downloads the four official assets, pins their SHA256 and asset IDs, verifies the tag/release identity, crate checksum, corresponding-source archive, runtime and notices, and stages the official bytes without rebuilding RaWMoCS. `W2_OFFICIAL_PROVIDER_STAGE_PASS` is provider staging only, not W2 circuit or browser admission. No site deployment.

## Next: W2 source-phase and circuit parity

Reuse the original QuPRS MPFR phase bridge; re-materialize the same CNF with exact weights and validate acknowledgement before invoking the official Worker ABI. The existing `gate.py`, `adapter.rs`, `native.rs`, `bridge.cc`, and `replay.py` are retained as the bounded W2 migration source (not a runnable official gate yet); remove the historical candidate extraction and substitute the exact official provider, then run the scoped differential replay. Prior W2a artifact and HH native/browser capture mismatch (run 46135961012) are historical evidence, not production dependencies. Preserve both raw mismatching CNFs; do not bypass matching or silently downgrade precision. No new workflows, no RaWMoCS compilation for browser, no release until W2–W4 pass.
