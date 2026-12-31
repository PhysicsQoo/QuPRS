# Benchmarking and reproducibility

QuPRS keeps correctness, experimental resources and measured performance
as separate evidence. Timeout, memory exhaustion and solver precision
limits are **not** equivalence certificates or timing samples.

## Correctness and source inputs

The versioned QASM corpus in `benchmarks/` and the original benchmark
identity definitions in `test/` are source-controlled. Representative
checks:

```sh
python scripts/paper_corpus_audit.py
python scripts/check_codspeed_shards.py
pytest test/test_backend_semantics.py test/test_solver_failure_matrix.py
```

The current primary-solver Simulation suite is
[`quprs-solver-inclusive-simulation-48-v7`](../../benchmarks/codspeed/suite_catalog.json):
24 core MQTBench Hybrid rows, 16 WMC EQ rows and 8 WMC NEQ rows.
Each pair uses both GPMC and RaWMoCS on Python and Rust. GHZ32 and
graphstate16 can terminate in RR; QNN4, W-state8, QWalk4 and QPE-inexact8
require WMC on their EQ pairs. The QWalk3 and QPE-inexact8 Random_Rotation
pairs require a WMC NEQ result. The eight Feynman RR rows remain in ordinary
correctness CI but are not timed in the recurring suite. The previous
32-, 44- and 48-row scopes remain readable under their original identities.
Native/core and solver-inclusive measurements keep separate identities.
Any change to fixtures, instrument, strategy, backend, solver invocation or
tolerance requires an explicitly qualified baseline migration.

Recurring Simulation uses deterministic adaptive LPT scheduling over the
actual pytest collection. The existing prefetch job freezes up to three
recent successful audited scheduling receipts; all five shards use the
same snapshot. On missing history, the historical seed and a conservative
cold-case estimate are used. New or retired experiments require no edits to
a shard assignment table. The registered scientific suite identity contract
remains independent: changing that registered inventory requires explicit
suite evolution. The final audit checks all five plan receipts and actual
case ownership. Scheduling elapsed costs are not CodSpeed CPU metrics.

## Performance

Use the project's [CodSpeed workflow](../../.github/workflows/codspeed.yml)
for measured algorithmic performance. CodSpeed Simulation without
subprocess tracking does **not** measure the full GPMC/Ganak solver
child-process path; solver-inclusive WallTime has different units and
cost boundaries. Never add or subtract those results or compare
unmatched runner, CPU, toolchain, source SHA or QASM cohorts as if they
were controlled A/B measurements.

For a numerical timing conclusion, record exact source/fixture IDs,
method, backend, solver, requested precision, verdict, executed stage,
CodSpeed mode and comparable runner cohort. Code-correctness CI and
performance conclusions require separate inspection; the absence of
a reliable performance sample does not establish zero regression.

Native recurring Simulation measures E2E only (eight outputs); the bounded
fairness pilot adds Grover2 and two Ganak controls (12 E2E outputs). Direct
solver-only timing is retained exclusively in the existing manual extended
`include_solver_cpu` mode (12 E2E plus ten solver-only outputs). Untimed exact
CNF count parity and Ganak printed-interval witnesses remain required in all
modes. The receipt binds the measured scope to the explicit workflow request;
untimed preflight output never counts as a measured sample.

## Reproduce a frozen comparison

The first accepted v7 baseline is QuPRS
[`4890c86b0fde7849efb0be7eecf315ae37ad0440`](https://github.com/PhysicsQoo/QuPRS/commit/4890c86b0fde7849efb0be7eecf315ae37ad0440),
tree `b72e564516194739dbf6d4d928a388a3f8db93e9`. The
[accepted PR run](https://github.com/PhysicsQoo/QuPRS/actions/runs/47796496668)
tested the identical tree at PR head `f6947230`, not a fresh measurement of
the squash commit. Its five shard receipts bind the actual cases,
solver invocation, runner cohort and source SHA. Historical CI artifacts
have a retention window; the source pins below remain in the tree.

- Check out that exact source. Use the
  [existing workflow's Simulation recipe](https://github.com/PhysicsQoo/QuPRS/blob/4890c86b0fde7849efb0be7eecf315ae37ad0440/.github/workflows/codspeed.yml):
  Linux x86-64, Python 3.12, pytest 8.4.2, pytest-codspeed 5.0.4 and
  `maturin develop --locked --release --features rawmocs-native`.
  Match the recorded Python patch, Rust compiler, package versions and host
  for a controlled comparison. The routine workflow uses a moving runner
  image and Rust stable; matching the lock or major version alone is not
  equivalent to pinning the environment.
- Verify the source-controlled
  [GPMC 1.0.2 pin](../../src/QuPRS/utils/gpmc-release.txt),
  [RaWMoCS release pin](../../scripts/web/rawmocs-release.json), and
  [CodSpeed CLI and instrument digests](../../scripts/codspeed-runner-pin.json).
  The `rawmocs-native` Rust build and the verified Python solver wheel are
  separate inputs. Preserve native library versions and binary hashes.
- For an inventory-only check after installing the workflow dependencies,
  use `python scripts/check_codspeed_shards.py`. It collects the registered
  48 identities and verifies the five-way partition without timing or solving
  circuits. Use the existing correctness CI for solver verdicts; do not
  change RR policy, the projective distance tolerance, WMC precision, or the
  distinction between EQ, NEQ and incomplete verification to gain speed.
- The measured Simulation call covers the complete verification API with
  subprocess tracking; it is not a bare-metal wall-time score. For a
  wall-time claim, use a single matched host/toolchain and unchanged inputs,
  precision, timeouts, and outcome policy; pair and alternate base/candidate
  runs with the same warm-up policy. Use the existing optional WallTime lane
  for its registered comparisons, not as a stand-in for full v7 timing.
  The [xMas Challenge rules](https://xmas.codspeed.io/#rules) specify their
  own frozen source and bare-metal Macro Runner. This source baseline
  documents reproduction only; it does not certify that runner or represent
  an official challenge entry.

## Optional resource observations

For memory and timeout experiments, use the resource observer outside
CodSpeed's timed code:

```sh
python scripts/profile_benchmark_resources.py \
  --case grover4 --walltime-seconds 90 \
  --solver-timeout-seconds 45 --memory-limit-mib 3072 \
  --output grover4-resources.json
```

`sampled_peak_tree_rss_mib` is a sampled process-tree total, **not**
a guaranteed instantaneous peak or an exact memory limit. An incomplete
resource experiment never licenses a positive scientific claim.

## Resource-limited benchmark outcomes

A normal verifier response of Timeout/MemoryOut or unknown is an incomplete
scientific outcome, not an execution failure. Recurring solver-inclusive
Simulation and API fairness retain its exact case identity, resource status,
solver invocation evidence and scheduling cost. Reports mark it as ineligible
for completed-verification/solve comparisons; incomplete pairs cannot establish
solver speedup. CodSpeed may still store instrument cost for the attempted
invocation: consult the outcome receipt before interpreting dashboard values.
Incorrect decisive verdicts, execution failures and missing evidence remain
hard failures. Independent correctness, native output-parity and release
qualification gates are not waived by this performance reporting policy.
