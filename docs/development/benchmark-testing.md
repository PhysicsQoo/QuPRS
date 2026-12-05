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

The historical 32- and 44-identity CodSpeed suites remain readable. The
current primary-solver Simulation suite has **48** API identities: ten
distinct MQTBench Hybrid pairs × GPMC/RaWMoCS × Python/Rust (40), plus four
solver-free Feynman RR pairs × Python/Rust (8). QNN and W-state use source-pinned
EQ pairs; QWalk4 and QPE-inexact8 use source-pinned Qiskit 2.6.3 opt2
`u3,cx` EQ pairs. Both primary
solvers must actually be invoked for these four families. RR may legitimately
terminate earlier for other Hybrid cases; the receipt distinguishes this
from WMC coverage. Ganak is not a recurring timed solver arm, but remains
available in the existing opt-in controls and untimed semantic handoff.
Native Rust/core and solver-inclusive measurements keep separate identities.
Any material change to fixture, instrument, strategy, backend, solver invocation
or tolerance requires an explicitly qualified baseline migration.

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
