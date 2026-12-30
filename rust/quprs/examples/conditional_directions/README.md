# Conditional direction inspector

From the repository root:

```sh
export QUPRS_SOLVER_PROVISION=external
cargo test --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --no-default-features --test conditional_directions
cargo run --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --no-default-features --example conditional_directions -- \
  rust/quprs/tests/fixtures/source_binding/bv03-original.qasm raw
```

Choose `raw` for unreduced gates or `rr` for the exact reduced representation.
The two representations can have different translation spaces.
The inspector works with Boolean outputs including nonlinear functions.
It expects nonconstant phases in eighth turns and at most 128 live variables.
Each mask bit references the corresponding entry of the printed native ID list.

A successful result describes a basis of hidden translations that leave
every output unchanged. The phase difference for a translation is an
input-dependent constant plus a sign from the indicated hidden linear form.
Rank zero means that only the trivial translation qualified. It makes no
claim about amplitudes. The example prints `UNKNOWN` on unsupported data or
when its budget of 2^22 term visits and expansion contributions is exhausted.
The budget applies to the difference calculations after parsing and
PathSum construction. No verification or solver settings are changed.
