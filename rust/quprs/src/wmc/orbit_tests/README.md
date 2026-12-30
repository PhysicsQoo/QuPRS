# Native trace probe

Test target only. No library option, dispatch or solver protocol changes.
Use a validated pair of unitary QASM inputs of the same positive width.
The output is the normalized complex trace of the left circuit times
the adjoint of the right circuit. It is a terminal query. Do not reuse
the projected polynomial as a circuit, state, or general residual.

From the repository root, with the native RaWMoCS build dependencies installed:

```sh
export QUPRS_SOLVER_PROVISION=external
cargo test --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --features rawmocs-native --lib wmc::orbit_tests::
export QUPRS_ORBIT_LEFT=../../benchmarks/Feynman/tof_4.qasm
export QUPRS_ORBIT_RIGHT=../../benchmarks/Feynman/h,y,z,t,tdg,cx/tof_4.qasm
export QUPRS_ORBIT_ARM=D QUPRS_ORBIT_SOLVER=rawmocs QUPRS_ORBIT_MS=8000
export QUPRS_STAGE_LEDGER=1
cargo test --locked --release --manifest-path rust/Cargo.toml -p quprs \
  --features rawmocs-native --lib wmc::orbit_tests::run::trace \
  -- --ignored --exact --nocapture
```

Cargo runs the test from the crate directory. Absolute input paths also work.
Set `QUPRS_ORBIT_SOLVER=gpmc` and point `QUPRS_GPMC_PATH` at GPMC
to use the corresponding process adapter. The timeout is cooperative
outside the counter. Use an external watchdog when measuring.

* A runs proportional reduction with zero RR tolerance and native trace encoding.
* B uses common Pauli flips at the output boundary, in the computational basis.
* C maximizes the number of independent flips using local basis changes.
* D uses a fixed projection when it touches the phase, with a capped trial
  and an unchanged baseline available otherwise. The score is a heuristic.

B through D return `ZeroTrace` directly for a certified negative sign.
The masks px, pz and qx, qz identify the input and output Hermitian Paulis,
using bit zero for wire zero. Detection is conservative and limited to 64
wires. No certificate is inferred from detection failure. For a completed
count the numeric trace is `(real + i imag) / sqrt(2)^twice`. The scalar
shortcut already includes normalization. The distance verdict is a numeric
observation at epsilon 1e-8. A timeout or error is inconclusive. Timings
are in nanoseconds. RR is nested in build and projection, and rejected
trial time is part of projection.
