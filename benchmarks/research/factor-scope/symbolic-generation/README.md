# Research: constant tables and isolated parity helpers

Overlay for the existing Direct Structured Handoff experiment. This is not a
default, router, FFI, or solver framework. Do not treat local wall time as
formal CodSpeed acceptance.

* Constant factors: tautological clauses have support and exact value 1 on
  every assignment. Two equal literal weights fold to that exact scalar; the
  variable stays in the universe, so its free-assignment multiplicity is
  unchanged. Some(0) is not missing support. Clause order, scalar fold order,
  surviving scopes and admission limits are preserved. No skipped table is
  built later during join or elimination.
* Isolated XOR: four distinct width-three parity clauses are equivalent to
  one Boolean graph, h = x XOR y XOR c. The helper must have no other hard
  occurrence. Summing its unique extension contributes exactly w_h(h), with
  no multiplicity factor of two. The helper and its four predicates and
  unary table disappear; one 4-cell factor over x,y remains. Weight tokens,
  normalization and SAT support do not change. Rounding may shift because
  the downstream elimination order can change. The XOR probe must retain and
  compare both complex components. Incomplete/overlapping definitions are
  rejected by the bounded recognizer, not projected away.

## Reproduce

1. Apply the sibling direct-structured overlays to the pinned research builds,
   then apply `rawmocs-symbolic.patch` in RaWMoCS and `quprs-symbolic.patch`
   in the QuPRS snapshot via `git apply --unidiff-zero`. Keep source size,
   width and resource admission unchanged. No Cargo workflow changes required.
2. Register `symbolic_constant.rs`, `symbolic_xor.rs` under tests and run both.
   The existing handoff and one-pass tests remain. For fixed CNF replay add
   `direct_handoff.rs`, `xor_replay.rs` and `allocation_research.rs` under
   examples and register the examples explicitly if needed.
3. Use `direct_handoff FILE 30 7 paired` for text/direct/constant and
   `xor_replay FILE 30 7 paired` for constant/XOR. Input reconstruction is
   common and outside these timers. Keep absolute deadline at six seconds.
   `parity_census.py` reports possible sites, not admitted proof or speed.
4. Run original GPMC on unchanged weighted DIMACS independently. Keep raw
   counts, timeouts, held-out labels and near-zero HOLD thresholds unchanged.
   `allocation_research FILE 30 direct|symbolic|xor` is a separate Linux
   diagnostic process. It counts Rust alloc/realloc and calls through the
   shared GMP allocator (including MPFR requests through it, not a per-library
   split), and requested byte totals. Those are not peak memory, nor should
   time with hooks be used for speed comparisons.
5. For full QASM→verdict use the same staged QuPRS research binary and
   `QUPRS_RESEARCH_HANDOFF=text|direct|symbolic|xor`; all other lane settings
   fixed. For constants, compare both signed count and verdict, then use
   `verify_e2e.py` from observed JSONL. For XOR compare original GPMC,
   normalized count gaps, and verdict separately; do not expect bit equality
   on changed arithmetic paths. Never claim a ratio for an incomplete arm.
