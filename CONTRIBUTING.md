# Contributing to QuPRS

## Branches and pre-merge checks

Open feature, bug-fix and performance pull requests against `dev`. Versioned
release candidates advance from `dev` to protected `main` after the
separate Release-Ready acceptance gate. Avoid merging performance experiments
directly into `main`.

Every code-affecting PR runs the applicable correctness and performance CI.
The `CodSpeed` workflow tracks **Simulation** benchmarks on both `main` and
`dev` pushes, and on affected PRs. It checks five complete, nonempty shards,
but a green CI result by itself **does not prove there is no regression**.

## First-party RaWMoCS solver co-development

RaWMoCS is developed as QuPRS's first-party WMC solver. Develop its research,
precision/count semantics, API/FFI, data representation and memory/performance
features against QuPRS's actual PathSum/RR/WMC requirements, not standalone
benchmarks alone. Mature solver changes need scoped, representative QuPRS
end-to-end evidence: include the encoding, routing, transfer, solving,
validation and fallback costs where relevant.

Before a RaWMoCS stable release, test the exact candidate commit with the
latest QuPRS dev using the existing applicable Embedded API, Rust/Python
and WASM contracts and targeted E2E. A research candidate is not a formal
registry release. Preserve public compatibility/status/deadline/cancellation
semantics; resolve shared defects with coordinated paired PRs rather than
leaving QuPRS permanently on an old solver. GPMC remains the independent
correctness/performance comparison and Ganak remains optional.

Immediately after an official RaWMoCS stable release, upgrade QuPRS dev
using the existing unified `scripts/web/rawmocs-release.py` release pin
and its admission workflow, including Rust locks, Python and WASM mirrors
and immutable reviewed official assets. Use the corresponding scope of
existing CI and CodSpeed, reusing applicable exact evidence; do not add
duplicate matrices or another permanent gate. Retain independent
repositories, workspaces, packages, and release cadences; version numbers
need not match. Formal publication and native/scientific admission remain
separate from development integration.

## CI scope and Rust test organization

Keep Rust production implementations separate from unit-test bodies.
Use an explicitly test-gated child module (for example
`#[cfg(test)] mod count_parser_tests;` and
`wmc/count_parser_tests.rs`) for tests that need private members.
Use crate `tests/` for public integration tests. Preserve feature
conditions, test names, assertions and visibility when moving tests;
do not expose internals solely for testing. A test-only path can avoid
unrelated product builds only when its independence is established.
Mixed or unknown production changes retain normal validation.

Routine correctness belongs to Dev Fast and the protected source matrix.
Regular performance comparison is solver-inclusive E2E; direct solver-only
timing and independent CNF research diagnostics are opt-in.
The WMC serial numerical diagnostic remains manually runnable; its regression
tests already run in normal source correctness. Keep Ganak as a comparison
solver without adding special routine workloads for it. Use real CI to
validate meaningful changes, batch related edits into one commit/PR, and
prefer removing duplicate work to adding new orchestration. Recheck the
original release objectives before promoting a candidate.

### Recurring Simulation coverage

The versioned 48-row suite has 24 core MQTBench rows and 24 add-on rows.
Each circuit pair uses both GPMC and RaWMoCS on both Python and Rust.
GHZ32 and graphstate16 retain the reduction-only decision path within Hybrid;
the add-on requires actual WMC invocation for both EQ and NEQ. Ganak remains
outside the primary matrix.

The independent correctness suite still runs the original Feynman pairs on
both backends: adder8 (arithmetic and Clifford+T including Y/Z), GF(2^4)
multiplication, Toffoli3, and VBE adder3 (the last two preserve reverse input
order). Native RR still measures direct Elim, HH and Omega cases. The four
Feynman families are no longer timed in the recurring Simulation suite, not
removed from correctness. Their historical versioned measurements remain
readable and are not interchangeable with the new scope.

## Platform support and release packaging

Regular development CI verifies affected source and solver correctness.
The protected `dev` → `main` release acceptance is where the existing
supported-platform matrix runs **before** building candidate distribution
archives. Candidate wheels and sdists are then installed and tested as
**actual artifacts**, not treated as validated from a source build alone.

Use [version compatibility and upgrade guidance](docs/development/v0140-migration.md)
for the three-stage gate, the Linux/macOS support boundaries, and the
required evidence. Do not add duplicate OS/Python matrices to ordinary PRs
merely to recheck packaging compatibility.

## Rust tooling and reproducibility

Use the rolling stable channel in `rust-toolchain.toml` for ordinary development
and existing CI jobs. The Docker planner and builder share one Rust/cargo-chef
installation. A cached Docker base remains valid until the normal base refresh;
we do not create six-week compiler-version PRs.

Record the actual `rustc -Vv`, `cargo -Vv`, commit, lockfile hashes, compiler flags
and platform for research and release receipts. The paired CodSpeed jobs bind
both source trees to one stable executable and preserve their respective locks.
Do not credit an algorithm with differences measured across compiler versions;
re-establish the comparison on the same compiler. For exact historical
reproduction set `RUSTUP_TOOLCHAIN` to the recorded compiler before building;
release publishing continues to use the admitted compiler rather than rolling
stable. Edition and resolver migration are independent from toolchain selection.

## Performance review for feat/fix -> dev

For changes to quantum-circuit reductions, circuit encodings, Rust/Python
backends, solver integrations, or benchmarks:

1. Inspect the CodSpeed PR report, linking the measurement and recording
   the exact candidate and comparison SHAs. Prefer a recent **`dev`** run
   (the PR target) over `main` when the branches have diverged. CodSpeed
   comparisons may use a configured default baseline, so verify the
   *actual* base SHA instead of assuming it is `dev`.
2. Check missing/new benchmarks, shard coverage, skipped cases and the
   Simulation benchmark measurements. Record any runner CPU and runtime
   differences before interpreting percentage deltas.
3. Investigate a material or repeated regression, including changes outside
   the modified test's name. Do not treat an arbitrary 10% difference on a
   changing GitHub-hosted runner as automatic evidence of a code regression.
4. For Ganak/GPMC invocation, subprocess startup, I/O, precision validation
   and other external-solver-heavy paths, CodSpeed Simulation omits or
   underrepresents substantial syscall/walltime cost. When those paths may
   have changed, use an additional same-host, fixed-toolchain Walltime A/B
   with warm-ups, repeated and alternated base/candidate runs (for example,
   ABBA), consistent solver binaries and input circuits.
5. Before merging, record the finding: no substantiated regression within
   measured scope, an investigated fix, or an explicitly acknowledged
   trade-off with benchmark evidence. If the baseline is absent or not
   comparable, say **unverified**, not **no regression**.

Changes limited to documentation, release notes or unrelated metadata do not
need a CodSpeed run. We deliberately do **not** make a noisy 10% CodSpeed
threshold a branch-protection rule. The protected `main` branch instead
requires its independent `Release-Ready / Required` acceptance check.

## Reproducibility

Record the circuit/strategy/solver/backend combinations, exact commit SHAs,
Python/Rust environment, runner CPU, CodSpeed mode, and sources of skipped
tests. Do not compare CodSpeed Simulation modeled CPU time with Walltime
seconds as if they were the same metric. Preserve historical baselines when
benchmark coverage, solver versions or measurement environments change.

## User-facing changes and release notes

A public pull request should describe the externally observable result, not
only the implementation. For API, Rust/Python or solver changes, specify
which entry points, parameters, defaults, verdicts, numerical thresholds,
resource guarantees or supported platforms change, and which remain
unchanged. Link the affected implementation and a small reproducible test;
where a solver is inconclusive, do not report that as inequivalence.

New or changed public examples must work in the environment they describe.
A successful source build is not a substitute for an installed wheel/sdist
check when packaging or supported-platform behavior changes. Conversely,
documentation-only contributions should use the existing documentation CI
without triggering a second platform release matrix.

Record user-visible compatibility changes under the **Unreleased**
CHANGELOG section until a release tag is actually published. Before an
official version is announced, confirm that the Python package version,
Rust workspace version, supported wheel targets and release notes agree.
After changing the shared Rust and matching Python version, synchronize all
three path-package locks before committing:
`python scripts/release_version.py --sync-local-locks` (add `--offline`
when the required Cargo cache is available). This updates the workspace,
standalone crate and isolated CodSpeed locks using Cargo, refusing changes other
than local package versions. Review and commit all affected locks with the
version change. Existing Dev Fast parity and CodSpeed locked-build checks remain
required; this command does not update external dependencies or release a package.
Only the protected `dev` to `main` Release-Ready gate admits the final
source and installed-artifact matrices. Do not rerun the source matrix on
`main` pushes after this mandatory acceptance. Keep the native required
check and PR-only ruleset active, without bypass; merge only the current
validated promotion tree (require the branch to be up to date before merging).
Wait for the existing exact-tree dev Pytest source run to complete successfully
before opening a dev-to-main promotion PR, so Release-Ready can reuse it.
Do not add a waiting job or rerun a completed matrix to enforce this order.
Dev push tests and explicit manual validation remain available. Generated Python stubs and native
Rustdoc must represent the exact matching source version.

### Release completion contract

A signed version tag is release intent, not evidence of a completed release.
A version is complete only after every required distribution and its public
readback succeeds: Python (PyPI), Rust (crates.io), the supported Docker
images, the stable documentation and Browser Playground, and the exact
corresponding-source delivery. A failed or skipped required lane must not be
reported as a completed version or promoted to the official GitHub Latest Release.

The signed Tag publisher consumes the completed Release-Ready delivery
candidate; it never invokes a source or package test matrix. If required
artifacts are missing or expired, repair the pre-Tag candidate rather than
rebuilding from the publisher. Manual package validation uses the existing
read-only Release Artifact Validation workflow. It has no independent PR or
push trigger; Release-Ready is the automatic package acceptance owner.
The existing `Release-Ready / Required` check now runs last: for an
unpublished version it includes the required delivery candidate. No new
required status context is needed. Do not merge until it succeeds.

The signed Tag publisher calls the existing Docker workflow after the exact
corresponding source is publicly verified, in parallel with Python/Rust
publication. Stable Pages follows the package registries. The Docker final
image inherits the tester stage; do not schedule a second tester build for a
signed release. Release image builds may import compatible cache layers but
never export a Tag-scoped build cache on the publication critical path.
The official GitHub Release job checks
every required job result and Docker, Docs and Browser readback output before
creating or publishing the Release. A skipped or failed lane cannot authorize
the official Release. External registries and Pages are not an atomic transaction:
individual channels may become visible during publication; resume missing work
using the same signed Tag and admitted bytes, rather than replacing public
immutable assets. Resume partial publication by rerunning failed jobs of
the original signed Tag workflow. The historical Rust-only recovery route
used for v0.15.0-rc.2 is retired; its original Tag and run history remain.

Corresponding source must be publicly obtainable when required before package
distribution. This is a prerequisite, not an official package release.
Prefer an immutable, independently accessible source-delivery location that
does not appear as an official GitHub Release. Never hide or remove source
needed by any already-public distribution. If no distribution has been
published, an abandoned source-only candidate may be withdrawn only after
checking all public registries and preserving the exact recovery evidence.

Resume partial publication using admitted bytes. Never overwrite conflicting
Python/Rust archives or corresponding-source assets. Docker tags are mutable:
repush the verified images for the current signed source and verify the
published manifests; do not classify a missing target tag or require its
previous digest to match. Never bypass authorization, signature, licensing,
source/relink, ABI, or numerical correctness checks. Avoid additional
permanent workflows, release controllers or redundant verification stages.

Prefer removing an unnecessary mechanism that causes a failure over adding
another defensive layer. Before adding a gate, retry, recovery path or test,
justify the distinct necessary responsibility and check whether an existing
mechanism can replace it. Remove superseded logic rather than keeping both.
Use actual CI evidence to evaluate reliability and total cost; never trade away
required correctness or release completion checks merely to reduce runtime.

Consolidate related fixes for the same engineering objective in one existing
pull request whenever they can be safely reviewed and validated together.
Do not open a new PR for each small follow-up or CI failure. Update the
existing PR branch and acceptance evidence instead. Split only when the work
has a genuinely independent scope, incompatible review or release timing,
or a concrete risk that warrants separate isolation.


### Release candidate for high-risk delivery changes

For high-risk delivery changes, publish and verify a release candidate before
promoting the final stable version. Prove actual Tag-driven publication and
public readbacks. If a defect requires another candidate, increment the RC
number; do not overwrite immutable published archives.
For v0.18.4, RC2 completed its first Tag-driven publication successfully;
stable-specific alias promotion still requires actual stable readbacks. Keep RC releases marked prerelease, never
promote them to GitHub Latest, Docker `latest`, or stable Pages/Browser.
Use the existing publisher and acceptance owners rather than a parallel
RC-only release architecture. Verify the equivalent versioned channels
and explicitly distinguish stable-only alias promotion from RC evidence.
Before the stable promotion, review the complete RC-to-stable diff as well
as the cumulative diff against the last stable release, and resolve material
regressions. No RC tag may be pushed until version normalization, source
review/admission and prerelease publication behavior are compatible.

### Pre-main version impact review (required for every promotion)

Before merging a version into main, review the complete proposed release
against the current main tree and the last published stable version. Do not
limit the review to the last PR, recent commits, or passing CI statuses.
Pin the current main and exact promotion candidate commit/tree. Inspect the
full changed-file inventory and each file's diff, including added, deleted,
renamed, generated, dependency, configuration, CI and documentation files.
For generated or binary changes, inspect provenance, inventory and the
corresponding source changes instead of pretending a textual diff is useful.
Reconcile the complete change set with the original version goals and
release notes; explain unexpected changes and remove unnecessary ones.

Assess functional/numerical correctness, API and platform compatibility,
dependencies and packaging, performance/resources, CI trigger and job
count, end-to-end release latency, first-attempt reliability, recovery and
maintenance cost. Compare like-for-like with the previous working version
using existing tests, benchmark and workflow evidence. Distinguish measured
results from estimates or untested impacts; use targeted existing tests
only where evidence is missing. For every material regression, identify its
cause and necessity, prefer eliminating or correcting the responsible change,
and re-evaluate the candidate. Do not accept an unexplained regression or
publish with unresolved material defects. A justified intentional trade-off
requires explicit owner acceptance with evidence.

Record the reviewed main/candidate SHAs, complete diff scope, impact and
regression findings, evidence and disposition in the existing promotion PR.
If the candidate or main changes, refresh the affected review and confirm
the actual validated merge tree before merging. This is a responsibility of
the existing pre-merge review, not a new workflow, receipt, approval layer,
or reason to repeat an already successful test matrix.


See [the current v0.15.0 upgrade preview](docs/development/v0150-migration.md)
for planned compatibility boundaries; it is not a published release.

## Documentation

### Python type stub synchronization

The Python class definitions in `src/QuPRS/pathsum/core.py` and Gate subclasses
in `src/QuPRS/pathsum/gates/` are authoritative. The committed
`src/QuPRS/pathsum/core.pyi` is a **generated** typing/documentation artifact;
do not change public signatures in the stub without updating the source.

Check after source or gate changes (requires only the pinned documentation
tooling, not a native Rust build):

```console
python -m pip install -r docs/requirements-site.txt
python scripts/generate_stubs.py --check
```

If a stub needs regenerating, use a development environment with QuPRS and
its native extension installed:

```console
python scripts/generate_stubs.py --write
python scripts/generate_stubs.py --check
```

Commit the updated stub alongside the Python source and review the diff.
The documentation CI runs the read-only check automatically on relevant PRs.
It verifies regular class members, dynamically attached Gate signatures,
docstrings and static Griffe resolution; the generated HTML is checked
separately. After a native development build, Dev Fast CI additionally
compares the **committed** stub with a fresh `--write` result using
`scripts/check_generated_stub.py`: declaration signatures, annotations,
return types and documentation must match, while cosmetic formatting is
ignored. A second regeneration must produce identical output. CI does
**not** commit or overwrite your generated stub.


Keep public documentation focused on installation, supported interfaces,
scientific behavior, configuration, reproducibility and contribution
instructions. Update relevant documentation when user-visible behavior changes.

Use pull-request discussions and the project issue tracker for task planning,
intermediate experiments, review decisions and investigation history. Do not
add stand-alone development diaries or dated experiment reports to the
maintained documentation tree. Preserve the scientific inputs and tests
required to reproduce supported behavior.
