# Opt-in signed-zero partial product pilot

Apply the preceding research patches (scope, arithmetic, allocation, operand shape, reuse, and cache) to the pinned RaWMoCS v0.5.1 source, then apply `axis-mul.patch` and copy `factor_axis_research.rs` into `src`. The reference path remains default. The candidate preserves the same four partials and final subtraction/addition order; only finite zero partials are assigned a signed zero directly. It does not cache, reassociate or change routing.

Copy `axis_partial_witness.rs` into `examples` and register it in the standalone crate if autoexamples is disabled. It checks each partial, final complex result, and signed zero at multiple precisions including nonfinite and extreme finite inputs. Use `axis_replay.py BINARY CNFs...` for count equality with `scope_probe.rs` (Digits30/exact original six-second admission). Confirm weighted counting separately with original GPMC `-mode=1`.

For same-binary performance comparisons enable only `RAWMOCS_RESEARCH_AXIS_PARTIAL=1` in the candidate; leave all probes and traces off. Preserve incomplete profiles, but do not compare them to derive speedups.
