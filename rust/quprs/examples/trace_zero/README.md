# Optional zero-trace check

This example compares two unitary QASM circuits using the public native
circuit reader. It checks whether conjugation maps the same input Pauli
to the same output Pauli with opposite signs. If it does, the trace of
the relative unitary vanishes, ruling out equivalence even up to phase.
The masks `px,pz` and `qx,qz` identify the input and output Hermitian
Paulis (bit 0 is wire 0, with both bits set for Y). This early return
provides no residual operator.

Run from the repository root with a working GPMC installation:

```sh
export QUPRS_SOLVER_PROVISION=external
cargo run --release --locked --manifest-path rust/Cargo.toml -p quprs \
  --example trace_zero -- \
  benchmarks/MQTBench/ghz_nativegates_ibm_qiskit_opt0_32.qasm \
  benchmarks/MQTBench/Random_Pauli/ghz_nativegates_ibm_qiskit_opt0_32.qasm gpmc
cargo test --locked --manifest-path rust/Cargo.toml -p quprs \
  --no-default-features --example trace_zero
```

To use native RaWMoCS, add `--features rawmocs-native` before the argument
separator and use `rawmocs` as the last argument.

The check is conservative and limited to at most 64 qubits. A miss,
including a larger input, delegates the original unmodified pair to
`check_equivalence` in Hybrid mode with proportional interleaving, zero
RR tolerance, and an eight-second verification budget starting after the
check. All other verification settings are the library defaults.
Hybrid numerical results retain their usual precision limitations.
An inconclusive result or a read or solver error gives no equivalence
decision. This example does not change the default verifier.
