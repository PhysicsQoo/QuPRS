# Complete-output support probe

Run from the repository root. The example tests whether every amplitude
with `(output & mask) == value` vanishes on a **single basis input**.
Wire 0 is bit 0. The three arguments after the source are decimal integers.

```sh
export QUPRS_SOLVER_PROVISION=external
cargo run --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --no-default-features --example structural_support -- \
  rust/quprs/tests/fixtures/source_binding/bv03-original.qasm 0 1 0
cargo test --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --no-default-features --test structural_support
```

- `PROVED` requires a zero certificate for every matching complete output.
- `REFUTED` includes a complete output with provably nonzero amplitude.
  The order is the power of 1−exp(iπ/4) dividing the residual sum before
  normalization. It gives neither probability nor phase.
- `UNKNOWN` preserves inconclusive cases. Use the original circuit for
  further verification. This example does not change any solver path.

The opt-in query consumes an exact RR result with affine outputs. It checks
nonconstant phase terms in eighth turns, including the divisibility conditions
on quadratic and cubic terms. Bounds are 64 wires, 128 live variables, 40 free
hidden directions per fibre and 16 unmeasured wires. The last bound limits
output enumeration. A single probe does not check a coherent input,
relative phase, or an amplitude threshold.

The circuit reader validates the native gate list. The example binds one
basis input before applying the gates. If exact RR leaves an inconclusive
query, the example retries using the unreduced gate representation. Each
attempt limits the estimated number of phase-term visits to 2^26 after
PathSum construction. These are work limits for this example, not a
wall-clock timeout. Unsupported phases, singular residual cases and budget
exhaustion can all yield UNKNOWN. Invalid inputs return an error.
