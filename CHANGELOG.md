# Changelog

## Unreleased

## v0.18.9 — Release maintenance

- Simplify current release review to one explicit, exact owner decision and avoid duplicate historical authorization paths. Preserve signed promotion, exact reviewed artifact identity, immutable public readbacks, existing solver versions and supported platforms. No solver, verification tolerance, or API change.

## v0.18.8 — Phase correctness and solver/toolchain maintenance

- Correct the order of the bra-side Pauli-Y operations so the conjugate phase is preserved; add an unreduced matrix regression. Add test-only QASM source-line binding checks without changing the public parser API.
- Move Rust workspaces to Edition 2024 and Resolver 3, track stable Rust, and share the Docker planner/builder toolchain. Keep the independently locked benchmark workspace, synchronize local path-package versions, and update compatible Rust dependencies.
- Update the admitted RaWMoCS Rust, Python and Browser/WASM distribution to v0.5.4, including the unified release asset identities. Keep GPMC and the optional Ganak 2.8.0 unchanged.
- Correct third-party NOTICE attribution and include the BuDDy notice in future distributions. Preserve earlier release artifacts.
- Preserve verification tolerances, solver selection and supported platform scope. Research-only routes are not enabled; no overall speedup is claimed.

## v0.18.7 — Browser release admission

- Verify the Browser artifact against the same owner-signed, exact dev-to-main squash promotion used for package admission. Preserve the existing manual and historical checks, exact source and delivery digests, and public readbacks.
- No solver, verification, benchmark, tolerance, or supported-platform changes. Previously published v0.18.6 artifacts remain immutable.

## v0.18.6 — CI reliability and engineering consolidation

- Keep Bra-CX rational scaling exact while multiplying by an integer directly, avoiding an intermediate rational allocation.
- Reuse the Intel macOS runner CMake installation when available; retain all existing source and deployment checks.
- Include changes to the pinned GPMC installer in CodSpeed selection and reject mismatched GPMC producer revisions in benchmark evidence.
- Extend benchmark catalog, scope, and reporting checks while retaining the five adaptive shards and the existing primary solvers.
- Keep timeout budgets, default precision and tolerances unchanged. Experimental encoders and rewrite algorithms are not part of this release.

## v0.18.5 — Primary solver benchmark coverage and numerical integrity

- Expand routine API Simulation to 48 identities: ten MQTBench Hybrid families paired across GPMC/RaWMoCS and Python/Rust, plus eight solver-free RR controls. QNN4, W-state8, QWalk4 and QPE-inexact8 use source-pinned EQ pairs requiring actual WMC invocation. Preserve 44 native measurements and historical suite compatibility; Ganak remains an optional control.
- Extend independent numerical-boundary coverage to admitted RaWMoCS Python and Rust (six cases); retain scalar and approximation provenance regression coverage. No verifier, solver or tolerance changes.
- Retain five adaptive shards and reuse verified official RaWMoCS wheels; report completed API verification separately from incomplete and print-limited results. Post-merge CI verified 48/48 API cases and five successful shards. No demonstrated speedup is claimed; the experimental RR term-cache change was rejected.

## v0.18.4 — Release reliability and CI efficiency (candidate)

- Consolidate the changes validated in RC1 and RC2: reuse exact pre-Tag delivery artifacts, eliminate redundant source/package matrices and obsolete release recovery paths, and complete the existing Required check only after delivery preparation.
- Determine source-asset presence from exact release metadata before anonymous SHA-256 readback; retry transient visibility failures with bounded backoff. Publish Docker and package lanes in parallel after public corresponding source is verified, without a separate Tag tester or Tag-scoped build-cache export.
- Wait for the completed exact-tree dev source matrix before opening the main promotion. RC2 eliminated the 16 duplicate source slots: Release-Ready 35m58s → 26m16s and 130.73 → 53.58 runner-minutes compared with RC1.
- RC2 signed Tag publisher completed on its first attempt in 7m58s (RC1 14m31s including recovery; second attempt 10m16s). Docker AMD64/ARM64 jobs took 308/244s versus 469/419s in RC1. These are measured candidate runs, not a long-term reliability guarantee or a stable-publication timing claim.
- The stable candidate changes only first-party versions and release documentation relative to RC2. Algorithms, numerical semantics, supported platforms, third-party dependency pins and distribution review scope remain unchanged. Stable Docker latest, Docs, Browser and final GitHub Release still require their own actual public readbacks; prerelease success does not certify stable alias promotion.

## v0.18.4-rc.2 — Publication reliability and critical path

- Use existing source-release metadata to determine asset presence, rather than probing an unpublished anonymous download URL. Require exact uploaded asset identity and digest; retain full anonymous SHA-256 verification before registry publication.
- Extend the existing transient public source readback retry sleep budget from 30 to 120 seconds. Return immediately on success, reject permanent errors and digest mismatches, and do not overwrite matching public assets.
- Do not export a Docker build cache from the signed Tag publisher. RC1 spent 180/218 seconds exporting ARM64/AMD64 caches after the images were pushed. Retain cache import and PR/manual cache export, native runtime smoke and public dual-registry manifest verification.
- Wait for the existing exact-tree dev source matrix before opening a main promotion, so Release-Ready can reuse it without an extra waiting workflow or matrix.
- Preserved RC1, stable/latest aliases and third-party dependency pins. The signed RC2 publisher [47313701814](https://github.com/PhysicsQoo/QuPRS/actions/runs/47313701814) completed on its first attempt; the prerelease was published on 2026-12-04.

## v0.18.4-rc.1 — Release reliability and CI deduplication

- Restore the fast signed-Tag publisher: consume the exact completed Release-Ready artifacts without rebuilding source or package test matrices on the Tag.
- Remove redundant main-push Pytest, standalone packaging PR matrices, the retired historical manual Rust-only recovery route and unreachable Tag rebuild logic. Retain the existing manual read-only package validation.
- Make the existing Required check finish after necessary delivery preparation; reuse native upload artifact IDs/digests and exact-source producer evidence. Keep signed current-main authority, historical stable review scope, immutable registry bytes and required publication readbacks.
- Run Docker publication in parallel with Python/Rust after corresponding source admission; do not repeat the release tester build. Restore safe SemVer prerelease / PEP 440 handling and isolate Docker latest, GitHub Latest and stable Pages/Browser from RC publication.
- Require a complete version diff and regression review before main promotion. Preserve algorithms, numerical semantics, supported platforms and dependency pins. The signed RC1 publisher [47294087523](https://github.com/PhysicsQoo/QuPRS/actions/runs/47294087523) published the prerelease on 2026-12-04 after a transient source readback failure and failed-job rerun; RC2 addressed the observed gap.

## v0.18.3 — CI efficiency, reliability and release simplification (candidate)

- Consolidate package validation into the shared release artifact workflow; remove redundant Release-Ready policy checks, obsolete CodSpeed diagnostics and repeated full Docker pytest runs.
- Separate packaging PR validation from Tag publication, retain full Release-Ready coverage, permit rerun-only replacement of stable-name intermediate artifacts, and retire the unreachable Tag-only wheel upload.
- Retain verified crate and sdist artifacts and record the actual native and Browser compiler identities. Reuse exact-source artifacts for review-only source, relink and final delivery preparation.
- Assemble the versioned release request and final delivery in the existing Release-Ready workflow. Preserve current native relink verification, signed historical external witness scope, exact content admission and explicit owner authorization.
- Make the verified signed Tag the release source of truth: reuse compatible verified artifacts or invoke the same read-only release gate on the tagged source when a candidate is absent or expired. Reconcile existing GitHub Release assets by SHA-256, upload only missing files, and retain existing PyPI/crates.io reconciliation and distribution review requirements.
- Consolidate Cargo lockfile parity into Dev Fast and allocate Native Cross-Platform PR runners only for explicit qualification.
- Preserve existing solver pins, numerical semantics, public verifier APIs and supported platform matrix. Release-only end-to-end validation and measured CI efficiency acceptance remain pending.

## v0.18.2 — CI maintenance and solver-inclusive benchmarking (candidate)

- Retire unused pytest-benchmark and HTML reporting; retain JUnit, coverage XML and scientific correctness checks.
- Keep bounded three-solver CodSpeed fairness, adaptive sharding and Native E2E-only routine simulation.
- Retain bounded signed APT recovery on hosted Ubuntu, including configured architecture variants, without relaxing package signature/hash checks or retrying dpkg configuration.
- Restore the v0.18.1 release admission and publisher contract: exact admitted bytes, complete source/installed matrices, independently reviewed corresponding source, license, relink and Final Delivery, owner approval and signed tag. Defer the new mandatory Admission Seal and coupled evidence/publisher restructuring; do not promote historical candidate evidence automatically.
- No verifier, solver pin, numerical tolerance or public API change. Formal exact-source acceptance and current-version distribution/publication approvals remain required.

## v0.18.1 — Pages publication reliability and solver-inclusive CI (candidate)

- Serialize and replay reviewed owned-path Pages updates with bounded non-force retries, preserve unrelated publication trees, and fail closed on conflicting owned-tree changes. Add immutable reviewed Docs artifact replay across trusted runs, deployment readback, and rollback checks.
- Track actual external solver processes in CodSpeed Simulation; retain the 44-case identity and scientific receipt contract, distinguish historical host-only series, and retain native WallTime/RSS for performance admission.
- Measure CI shard costs, reuse locked dependency caches, centralize bounded signed APT provisioning, and retire stale research push triggers without removing unique scientific checks.
- Keep the existing verifier algorithms, solver pins, public APIs, numerical tolerance and verdict semantics unchanged. No third-party dependency upgrade is intended.

Release admission remains pending: exact candidate tests and distribution review, new immutable artifacts and explicit owner authorization, signed tag publication, and trusted-main cross-run Docs replay/public byte readback. No rebuild at tag publication. Historical v0.18.0 authorization is not authorization for v0.18.1.

## v0.18.0 — RaWMoCS native integration and solver selection (candidate)

- Integrate the pinned RaWMoCS 0.5.1 native solver across Rust and Python, and the corresponding WASM solver selection in the browser Playground.
- Preserve explicit solver identity and admission, locked dependency resolution, and the existing EQ/NEQ/UNKNOWN semantics; no default solver or numerical tolerance change is introduced by this version bump.
- Reuse scoped source and license evidence collected for the preceding integration tree. The native distribution hold remains in force until the exact versioned artifacts, corresponding sources, notices, and rebuild/relink contract have been reviewed and explicitly approved.

## v0.17.3 — Playground reproducibility, guarded inputs and site publication reliability (candidate)

This v0.17.x maintenance candidate consolidates the already source-verified
homepage, Browser Playground and GitHub Pages improvements made after the
**signed v0.17.2** release. It does **not** change native Rust/Python quantum
algorithms, public verifier APIs, numerical tolerances, WMC solver contract,
EQ/NEQ/UNKNOWN semantics, dependencies, or the qualified platform matrix.

- Preserve full main-branch ancestry when promoting the site changes from
  `dev`, without overwriting either the signed v0.17.2 tree or its history.
  Consolidate the existing Website CI and Dev publishing entrypoints and
  preserve the exact-source, serialized gh-pages publication contract.
  Add release-safe Pages build provenance and reuse Rust Browser Core caches
  without skipping native, WASM, GPMC or Chromium validation.
- Improve the Browser Playground's trusted result lifecycle and accessible
  responsive QASM editors, including the circuit swap, caret position,
  keyboard indentation/shortcuts and local JSON case import/export.
  Restoring a prior report restores its requests only; prior verdicts are
  not trusted and require a fresh browser-local verification.
- Enforce a per-circuit 256 KiB UTF-8 admission limit consistently for
  typed/pasted QASM, file uploads and JSON import/export. Include request
  SHA-256, source-identified Rust/WASM and pinned GPMC binary provenance
  in browser reports. Metadata records origin and is **not** a certified
  mathematical proof, error bound or independent solver attestation.
- Keep the 14 independently matrix-checked Browser examples, provenance
  readback and actual Rust/WASM/original MPFR-GPMC differential tests.
  The separately retained 22-case Stable-v0.17.2/Dev research comparison
  reported matching observed verdicts and numerical estimates, but its
  one-shot experimental workflow is **not** merged into this release.
- Retain immutable `/playground/v0.17.0/` through `/playground/v0.17.2/`
  historical snapshots. A new stable browser version is promoted only
  after signed-tag release and independently verified Pages deployment.

**Release gate:** align the shared Rust and Python version plus both Cargo
lockfiles at `0.17.3`, with no third-party dependency drift. Require the
existing source/native and Rust/WASM/GPMC/Chromium checks, Cargo lockfile
parity, cross-platform wheels/sdist/crate and Release-Ready Main gates,
followed by a separately approved signed RC/stable tag, both registries,
GitHub Release and the exact-source immutable Playground/Docs publication.
This candidate entry is **not** evidence that v0.17.3 has already been
signed, published or promoted.

## v0.17.2 — Documentation, Browser Playground UX and CI reliability (release candidate)

This patch candidate consolidates changes since the **signed v0.17.1** release.
It does **not** change the quantum equivalence-checking algorithms, Rust/Python
public verifier APIs, numerical tolerance or EQ/NEQ/UNKNOWN verdict semantics,
the solver selection contract, or supported Python/platform matrix.

- Improve the homepage and Browser Playground navigation, layout, accessible
  editor controls and persistent light/dark themes. Add a circuit A/B swap
  control and a direct TACAS 2026 paper link. Browser examples and results
  remain demonstrations and numerical diagnostics, not formal certificates.
- Upgrade the documentation site to Zensical 0.1.2. Keep its native navigation
  and version menu, without injecting a custom header. Integrate the Rustdoc
  version selector using supported native Rustdoc HTML/CSS extension points,
  with versioned documentation, link and browser regression checks.
- Remove the completed, one-time stable-documentation main-push backfill.
  Prevent repeat dev-push validation by routing Browser, Homepage and
  documentation checks through their existing PR/reusable/publishing owners.
  Preserve independent source-matched publication and immutable historical
  documentation/Playground snapshots.
- Retire the completed manual Python reduction profiling Action while
  retaining its reproducible research sources. Enforce the reviewed
  49-workflow inventory budget. Route policy-test-only release changes
  through existing Dev Fast checks instead of the full package preflight.
  Keep full source, wheel/sdist, signed release and solver acceptance gates.

**Release gate:** align shared Cargo/Python version and both Cargo lockfiles;
pass exact-head PR/Release-Ready source and installed-artifact validation,
including Linux/macOS x86-64/ARM64 and Python 3.11–3.14; verify the signed
annotated tag and dual-registry/GitHub Release artifacts; then validate
independently published versioned docs, native Rustdoc and immutable
Playground assets from the signed source. This source entry is **not**
evidence that the tag, packages or site have already been published.


## v0.17.1 — Browser Playground patch release (candidate; not yet published)

This release candidate extends v0.17.0 with site-only maintenance. It does
**not** change the native Rust/Python verification algorithms, public solver
APIs, numerical verdicts, tolerances, Python dependencies or platform support.

- Publish the optional Browser Playground from separately verified signed
  stable sources. Immutable `/playground/vX.Y.Z/` URLs retain source SHA and
  complete asset digests; the default `/playground/` alias follows only a
  successful stable publication. The protected `/playground/dev/` preview is
  independently updated and does not overwrite immutable release history.
- Add 14 source-controlled, categorized OpenQASM circuit-pair examples, with
  an independent small-unitary oracle and real native/Rust-WASM/GPMC Chromium
  differential checks. They are demonstrations, **not proof certificates**.
- Improve the local-only browser editor, example filtering, accessible
  controls, invalid-input messages and distinctions among EQ, global-phase EQ,
  NEQ, UNKNOWN, stopped and timed-out requests. Projective distance remains
  global-phase invariant and its numerical estimate is not a certified bound.
- Retain the existing `gh-pages` writer serialization, protected branch
  admission, cancellation semantics, and bounded WASM resources. The signed
  `v0.17.0` historical Playground snapshot is separately qualified and is
  not reconstructed from current `dev` assets.

**Release gate:** source/lockfile consistency, existing cross-platform native
wheel/sdist/crate and solver regression tests, browser native/Chromium/GPMC,
independent published-site hashes, then separately signed stable tag and
package publication. This changelog entry does not assert that any of those
future release operations has completed.

## v0.17.0 — Browser Playground and versioned documentation (stable release candidate)

This entry records the **v0.17.0 stable source candidate**, not a claim
that the stable Git tag, registries or documentation have been published.
The stable candidate promotes the tested v0.17.0-rc.2 implementation without
new algorithms, public API changes, solver defaults or dependency upgrades.
Refer to the v0.17.0-rc.1 and v0.17.0-rc.2 entries below for the underlying
feature and deployment changes.

### Included and qualified functionality

- Keep the optional browser-local Rust/WASM + GPMC workbench with its
  **restricted unitary OpenQASM 2/3 subset**, explicit numerical uncertainty,
  cancellation, 200-second watchdog and **512 MiB per-WASM-module**
  linear-memory limit. Browser outputs are not independently certified
  equivalence proofs, and the limit is not total browser-process memory.
- Retain the verified homepage link to `/playground/`, the guarded automated
  `dev` publication path, isolated `gh-pages` updates, versioned Python/Rust
  API documentation and native Rustdoc version navigation. Until a separately
  qualified stable-publication workflow replaces it, the default
  `/playground/` still tracks the **latest successfully validated dev build**,
  not necessarily the latest stable package. Immutable per-version Playground
  URLs and an app version selector are not promised by this release.
- Preserve Python/Rust numerical result distinctions
  (`Equivalent`, `Not Equivalent`, `Unknown`, `Error`), phase/tolerance
  contracts, optional external GPMC/Ganak solver semantics and existing
  native algorithms. No new generally certified formal-verification engine
  or performance superiority guarantee is introduced.

### Distribution and stable-release acceptance

- Align the public Python version `0.17.0`, Rust workspace/standalone crate
  version `0.17.0`, both Cargo lockfiles and the standalone Python/Rust
  release metadata. No third-party dependency is changed.
- Preserve CPython 3.11–3.14 on the previously qualified Linux x86-64/ARM64
  and macOS **15+** Intel/Apple Silicon wheels, plus source distribution and
  independently packaged Rust crate. Windows wheels, macOS 14 wheels and
  free-threaded Python remain outside the qualified release matrix.
- The predecessor signed `v0.17.0-rc.2` tag was published with dual-registry
  release workflow and successfully validated installed artifacts. This is
  historical RC2 evidence, **not a substitute for stable-candidate CI**.
  Promote the new source only after exact-head dev CI and protected
  `dev` → `main` Release-Ready admission, including 16 cross-platform
  source checks, 4 wheel builds, 16 installed-wheel smokes, 2 sdist smokes,
  standalone crate and negative policy checks.
- Creating the stable Git tag, publishing PyPI/crates.io and promoting stable
  documentation are **separate, gated actions**, not performed by this
  source metadata change. Existing Pages publication environments and
  permitted branches remain unchanged.

## v0.17.0-rc.2 — Browser Playground publication and release qualification (release candidate)

This entry describes **RC2 candidate source**, not confirmation of a published
Python/Rust package or a signed release tag. RC2 retains the v0.17.0-rc.1
scientific algorithms, public APIs, solver defaults and numerical verdict
contracts. The additional scope is reviewed website publication reliability.

### Public website and browser workbench

- Deploy the separately validated Browser Playground automatically after
  reviewed, protected `dev` changes. Publish only `gh-pages:/playground/`
  using the existing branch and a shared guarded website workflow; no new
  GitHub Environment, publication branch or routine manual dispatch is needed.
- Preserve upstream notice and source-patch bytes exactly while continuing
  strict whitespace checks for first-party Playground assets. Require native
  Rust, WASM, MPFR/GPMC and Chromium differential checks before publication,
  reject stale source revisions and verify the public source identifier and
  HTML, Worker, JavaScript and WASM asset digests after the Pages build.
- Make the homepage Browser Playground heading link directly to the verified
  live `playground/` route. Publish the homepage independently, preserving
  documentation, Rustdoc, previews and unrelated Pages content.
- The present `playground/` route follows the **latest successfully validated
  `dev` publication**, not necessarily the most recent stable package release.
  Stable-tag automation, immutable per-version browser URLs and a Playground
  version selector remain future, separately qualified work.

### Release admission and compatibility

- Keep the v0.17.0-rc.1 restricted OpenQASM, browser-local computation,
  numerical uncertainty, 200-second watchdog and per-module 512 MiB WASM
  linear-memory limitations. Neither browser estimates nor a zero reported
  distance constitute a general certified equivalence proof.
- Retain the supported native platforms and installed-wheel/sdist plus
  standalone Rust crate acceptance. RC2 preparation does not publish packages,
  modify historic stable documentation or create a Git tag. Promotion requires
  an exact-head protected `dev` → `main` Release-Ready review and subsequent
  separately authorized, signed RC2 publication.

## v0.17.0-rc.1 — Browser workbench and website integration (release candidate)

This entry describes **candidate source**, not an already published release.
Native Python/Rust verification and its solver selection, tolerance and verdict
contracts remain independent of the optional web application. Confirm actual
package availability through the release registries, not this changelog.

### Optional browser verification

- Add a browser-local workbench with QuPRS Rust and an independently built
  GMP/MPFR GPMC counter compiled to WebAssembly, using Workers for supported
  unitary OpenQASM 2/3 input. This is a **restricted subset**, not a generic
  OpenQASM 3 implementation; measurements and arbitrary classical programs
  are unsupported.
- Keep the three verification modes (reduction rules, WMC-only and Hybrid)
  and display the projective Hilbert–Schmidt distance estimate when available.
  Numerical estimates, including zero, are **not** certified error intervals
  or independent exact-equivalence proofs. A timeout, solver error or
  inconclusive computation must not be represented as an equivalence verdict.
- Provide browser-side Stop and a **200-second wall-clock watchdog**.
  Each WASM module is limited to **512 MiB of linear memory**, which is *not*
  a bound on total browser-process memory or combined Worker allocations.
  Comparisons with native Rust require matching circuit inputs and methods;
  native and browser timings are not interchangeable.
- Browser calculations use the viewer's CPU and memory; static assets are
  delivered by GitHub Pages. No remote QASM verification backend, GPU
  acceleration or server-side source upload is part of the workbench.
  The Playground URL is available **only after separate Pages publication
  and real public-site verification**; package release alone does not deploy it.

### Documentation and website

- Add a public project homepage and stable Rust API Reference entry, without
  displaying internal PR-preview directories in the public navigation.
- Unify path-scoped Website CI for homepage, Browser WASM, strict documentation,
  versioned documentation and generated Rust/Python API references, retaining
  fail-closed required results and isolated Pages publication permissions.
- Include a manifest-backed version selector for **newly generated** native
  Rustdoc, preserving Rustdoc search and its original interface; historical
  immutable API docs are not silently rewritten. The selector's isolated
  preview, Chromium navigation and generated API-reference checks passed
  before its integration into the candidate source.

### Native packaging and compatibility

- Retain the v0.16.0 supported native distribution baseline: CPython
  3.11–3.14 with the documented Qiskit compatibility constraints,
  Linux manylinux x86-64/ARM64 and macOS **15+** Intel/Apple Silicon
  wheels, source distribution and independently packaged Rust crate.
  Do not infer Windows wheels, macOS 14 wheels or free-threaded CPython
  support from source-only tests.
- Keep source-angle provenance, phase handling, per-call tolerance,
  independent GPMC/Ganak solver contracts and distinct Equivalent,
  Not Equivalent, Unknown and Error outcomes. No new third-party solver,
  default verification method or formally certified general algorithm
  is introduced by this release.
- Release acceptance remains gated by exact-source Python and Rust tests,
  cross-platform source and installed-artifact smokes, standalone crate
  preflight, solver portability and the protected `dev` → `main`
  admission policy. Diagnostic-only workflows and research prototypes
  are not part of the candidate payload.


## v0.16.0 — Python 3.14 and native Rust modernization

This entry describes the v0.16.0 release source and its intended distribution
contents. Verify published availability using the official GitHub Releases,
PyPI and crates.io version pages; a source checkout or changelog entry alone
does not establish that this stable version has been published.

### Supported Python versions and packaging

- Qualify standard CPython 3.11–3.14 across Linux x86-64/ARM64 and
  macOS 15+ Intel/Apple Silicon, with full source and installed-wheel smoke
  coverage. Python 3.14 uses Qiskit 2.x; Qiskit 1.x is not claimed for
  Python 3.14. Free-threaded Python 3.14t is not supported.
- Modernize the native extension to PyO3 0.30.1 and the CPython 3.11 stable
  ABI (`cp311-abi3`) while retaining the public
  `QuPRS._pathsum_rust` module.
- Move the Rust core source directory from `rust/pathsum` to
  `rust/quprs`, preserving the published `quprs` crate name and Rust
  API, existing Python entry points and native verification methods.
- Maintain independently resolved Rust workspace and standalone crate
  lockfiles, reproducible packaging and native GMP/MPFR build qualification.

### Compatibility and scientific correctness

- Preserve the TACAS-oriented Path-sum reduction and residual WMC methods,
  independent GPMC/Ganak adapters, source-angle provenance, existing
  per-call numerical tolerance contracts and distinct
  Equivalent/Not Equivalent/Unknown/Error outcomes.
- Do not introduce a third production WMC solver, change the default solver,
  or claim certified performance gains from hosted-runner measurements.
- Continue publishing supported-platform wheels, an sdist and the Rust
  crate through verified independent registry workflows.

## v0.15.1 — Solver distribution and release reliability

This entry describes the v0.15.1 maintenance-release source and distribution
contents. Confirm availability from the official
[GitHub Releases](https://github.com/PhysicsQoo/QuPRS/releases),
[PyPI](https://pypi.org/project/QuPRS/), and
[crates.io](https://crates.io/crates/quprs/versions). A changelog entry in a
source checkout is not proof that a distribution has been published.

### Solver distribution and installation

- Remove the GPMC Git submodule and bundled third-party source checkout.
  QuPRS source checkouts now provision the pinned **GPMC v1.0.2** CLI release
  using a source-identity, platform, archive and executable digest check.
  Provisioning uses an authenticated release artifact or a verified local cache;
  the installed Rust crate still relies on explicitly available external solvers.
- Pin GPMC v1.0.2 across Linux, macOS and Windows x86-64/ARM64 artifacts to
  one upstream source commit. An explicit `QUPRS_GPMC_PATH` override remains
  authoritative, with missing overrides failing rather than silently falling back.
- Preserve the existing `manylinux_2_28` wheel portability contract by
  building GPMC from the *same pinned upstream source* against the wheel's
  native toolchain. The published Ubuntu 22.04 GPMC CLI has a newer glibc
  baseline and is **not** repackaged directly into older manylinux wheels.
  Source builds using the released native CLI require compatible GMP/MPFR
  runtime libraries; the platform pin is not a promise of universal portability.

### Verification and release engineering

- Build and smoke-test release wheels as independent per-platform pipelines
  rather than waiting for all platforms' wheel builds to finish. Retain the
  full four-platform, three-Python-version installed-wheel smoke requirement,
  source-distribution smokes, Rust crate preflight and fail-closed Release-Ready.
- Eliminate obsolete recursive submodule checkout from the shared release
  builder and its paired read-only validation/publishing workflows.
- Validate generated Codecov XML before upload, reduce redundant Rust-core
  execution across Python versions, and avoid duplicate CodSpeed runs on PR
  description edits.
- Add Path-sum operator-level regressions for internal variable capture
  during composition and bound-variable renaming under native reduction.
- Keep GPMC's native release and ABI qualification in its own repository.
  QuPRS retains opt-in consumer integration checks plus routine adapter
  correctness tests; it does not rerun upstream release qualification on
  every PR.

### Compatibility

- No intentional changes to public Python/Rust verification API contracts,
  default solver selection, tolerance semantics or Path-sum algorithms.
- The **source-build solver provisioning path changes**: users who relied on
  the removed GPMC git submodule must use the pinned release provisioning or
  supply an explicitly selected solver executable.
- As in v0.15.0, Python 3.11–3.13 and Qiskit 1.x–2.x remain the stated Python
  compatibility range. Windows release-asset pins do not imply a new Windows
  Python-wheel support commitment.


## v0.15.0 — Process supervision, public API typing and versioned docs

This entry describes the v0.15.0 source and distribution contents. Confirm
official availability using the matching [GitHub Release](https://github.com/PhysicsQoo/QuPRS/releases),
[PyPI distribution](https://pypi.org/project/QuPRS/), and
[Rust crate version](https://crates.io/crates/quprs/versions).
A source checkout or preview is not a published package.
Versioned documentation is published separately from the Python package.

### Python/Rust execution

- Add opt-in process-supervised Rust verification via
  `check_equivalence(..., backend="rust", safe_mode=True)`. The default
  `safe_mode=False` retains the existing in-process PyO3 behavior. Safe mode
  executes the same verifier and returns the existing result type; it does
  **not** silently switch Python calls to the standalone `QuPRS_cli`.
- Bound supervised-worker lifetime and propagate failures without converting
  timeouts or resource-limit errors into equivalence verdicts. Memory and
  process-tree enforcement depend on the operating system and supported
  mechanisms; see the [Python/Rust isolation guide](docs/python_rust_isolation.md).

### Public API, examples and documentation

- Provide source-derived Python class and dynamically mounted PathSum gate
  references alongside native Rustdoc through the Zensical documentation site.
  The generated `core.pyi` and packaged `py.typed` expose the public typing
  contract for installed wheel/sdist consumers.
- Add runnable installed-package examples for equivalence, inequivalence,
  global phase, explicit solver selection and optional supervised execution.
- Document Elim, HH and Omega with their preconditions, phase/output-map
  witnesses, normalization factors and termination boundaries. These algebraic
  witnesses do not imply verifier completeness or byte-identical Python/Rust
  internal IR representations.
- Prepare immutable versioned documentation beginning with **v0.15.0** plus
  independently updated `dev` and `stable` aliases. Publication of
  `/docs/v0.15.0/` and the stable alias occurs only after the official tag;
  v0.14.x documentation is not retroactively backfilled.

### Numerical correctness, solver integration and release checks

- Expand independent direct weighted-CNF regression coverage for GPMC and
  Ganak using exact rational-complex Boolean model enumeration, including
  satisfiable and unsatisfiable CNFs, conjunctions of clauses, signed complex
  weights, conjugate pairs and cancellation.
- Preserve solver-specific observations, `unknown` and failure provenance.
  Neither floating Complex WMC output nor a tolerance-dependent reduction is
  an unconditional exact-equivalence certificate; no new solver fallback or
  default solver is introduced.
- Check generated public API signatures, installed artifact behavior and
  source/scientific-documentation consistency. Native Rust release checks
  verify that the locked archive matches its preflight checksum before Cargo
  publication; Python and Rust publish independently after shared verification,
  and the GitHub Release follows only after both succeed.
  They also test standalone solver-free consumers with optional native features disabled.
  The full cross-platform
  source and wheel/sdist matrices remain mandatory at formal Release-Ready;
  ordinary documentation PRs do not repeat those expensive matrices.

### Compatibility and migration

- Retain Python **3.11–3.13**, Qiskit **1.x–2.x**
  (`qiskit>=1.0.0,<3.0`), Linux x86-64/ARM64 and macOS **15+**
  Intel/Apple Silicon release targets. This version does not claim
  Python 3.14/3.14t, Qiskit 3.x, macOS 14 wheels, or full Ubuntu 26.04
  qualification.
- Preserve the public `check_equivalence` entry point, default solver
  selection behavior and independent RR, phase and projective-distance
  tolerances. Experimental d4 integration and a certified Complex WMC solver
  are **not** production features of v0.15.0.

See the [v0.15.0 upgrade guide](docs/development/v0150-migration.md)
for supported-platform details and upgrade guidance.

## v0.14.1 — Rust CLI resource supervision and maintenance

### Rust CLI reliability and resource controls

- Supervise each native CLI invocation in a separate worker process with an
  end-to-end timeout covering input parsing, verification and worker cleanup.
  The default timeout remains 600 seconds.
- Add an optional Linux delegated-cgroup-v2 worker-tree physical-memory limit
  (`--max-memory-mib`) and an independent Unix virtual address-space limit
  (`--max-address-space-mib`). Unsupported or unenforceable requested limits
  fail closed; the address-space limit is not an RSS limit.
- Bound stdout and stderr capture independently, clean up worker temporary
  files, and suppress partial equivalence verdicts on timeout, cancellation,
  output-limit or resource-supervision failure. Document exit statuses and
  platform limitations in the [Rust CLI resource guide](docs/rust_cli_resource_limits.md).
- These controls are for trusted local execution and are not a sandbox
  against a malicious external solver. They introduce process-supervision
  overhead; no cross-platform or solver-inclusive speedup is claimed.

### Verification, tooling and documentation

- Tighten native CLI regression checks so `not_equivalent` cannot satisfy an
  `equivalent` test through substring matching; preserve solver and
  scientific verdict semantics.
- Improve CodSpeed source-impact classification and paired
  solver-inclusive benchmark evidence. The measurements remain observational
  rather than a fixed-percentage release gate.
- Consolidate public documentation for installation, supported QASM inputs,
  solver adapters and numerical behavior. Remove obsolete documentation
  references from six opt-in workflow source-file manifests while preserving
  the functional verification jobs.

### Compatibility and distribution

- No change to the public Python equivalence API, RR/WMC algorithms,
  GPMC/Ganak source, default numerical tolerances or existing Python
  3.11–3.13 / Qiskit 1.x–2.x compatibility claims.
- The `QuPRS_cli` program is built from the Rust workspace; do not assume a
  standalone executable is installed by the `QuPRS` PyPI wheel. Wheel/sdist
  validation still covers the Python package and native Python extension.

## v0.14.0 — Per-call reduction tolerance and projective-distance WMC

### Numerical verification

- **Breaking:** Default weighted-model-counting numerical acceptance now uses
  `approximate_distance_tolerance=1e-8` (projective Hilbert-Schmidt
  distance), for Python, PyO3 and native Rust. An explicit `None` also
  selects the same default, not another WMC classifier.
- Remove `wmc_magnitude_tolerance` from the public Python/PyO3 API and
  typed native Rust `VerificationOptions`; callers must use a physical
  projective-distance threshold. The obsolete
  `check_equivalence_with_tolerances` native Rust entry point and the
  magnitude-classifier branch are removed. This is an API-breaking change.
- Keep `phase_tolerance` (`wmc_phase_tolerance` remains an alias) independent
  of the local `rr_tolerance` and WMC projective-distance threshold.
  Per-verification Python reduction contexts and caches are isolated.
- Preserve numerical count provenance via `wmc_numerical_verdict`,
  `wmc_printed_verdict`, `wmc_precision_reason` and
  `wmc_solver_invoked`. A finite Solver count is **not** an
  unconditional equivalence certificate. Finite Solver counts use the
  common projective-distance classifier; printed uncertainty and
  nonphysical magnitude overshoot remain separate diagnostics.
- In the native Rust GPMC path, preserve source `PhaseCoeff` until
  high-resolution complex weights are evaluated using tolerance-adaptive
  MPFR (96-bit default for small residuals at projective tolerance `1e-8`,
  with additional guard bits and phase-term scaling), and serialize a
  corresponding number of decimal digits without an intermediate `f64`
  conversion. A singleton phase skips the expensive full-PhaseCoeff hash
  cache; repeated phases still reuse computed weights. No changes are made to GPMC or Ganak source,
  no implicit Solver fallback and no second GPMC solve.
- Remove the mutable Python `config.TOLERANCE`, `set_tolerance()`
  and `get_tolerance()` APIs, the `wmc_policy` selector and the
  redundant `decision_basis` result field.
- Rust accepts a per-call RR tolerance through a conservative aggregate
  upper bound for fully reduced diagonal residuals; exact HH/omega rules
  and source angles remain intact. Hybrid now executes the identical
  tolerance-aware RR stage as RR-only (no terminal proof probe) and
  directly converts its final residual PathSum into CNF/WMC when RR is
  inconclusive. No strict-RR replay or alternate residual is introduced.
  Approximation provenance is informational, and only one Solver
  invocation is permitted on WMC fallback.

### Compatibility and source semantics

- Support Qiskit **1.x and 2.x** with `qiskit>=1.0.0,<3.0` metadata, on
  the existing Python **3.11–3.13** and Linux x86_64/ARM64 and
  macOS 15+ Intel/Apple Silicon targets. The `pqc_generator`
  compatibility layer handles Qiskit constructor API differences.
  Qiskit 3.x, Python 3.14/3.14t and macOS 14 prebuilt wheels
  are not claimed as supported by this release.
- Add native Rust support for a **bounded OpenQASM 3.0 unitary subset**
  (including `stdgates.inc`, qubit declarations, supported gate angles
  and standalone `gphase(theta)`) without converting through QASM2.
  Measurement, reset, classical control, custom gate definitions and
  general OpenQASM 3 are explicitly rejected rather than ignored.
- Preserve Qiskit `QuantumCircuit.global_phase` through the Python
  source-miter path; the Python-to-Rust QASM2 bridge continues to reject
  unequal explicit phases it cannot faithfully transport. The
  Qiskit-object phase representation is floating-point, unlike native
  Rust source-literal angles.

### Testing, CI and packaging

- Validate independent near-boundary source oracles, final Hybrid RR
  residuals, Python/Rust × Ganak/GPMC conformance and a 20-circuit,
  two-backend register-partition Operator oracle regression matrix.
  An RR-only `unknown` is permitted; a Hybrid/WMC negative outcome
  must explicitly be `not_equivalent`, not Timeout or unknown.
- Consolidate CodSpeed into the five-shard design with the retained
  32 legacy Simulation identities and additional Qiskit 2.6.1-generated QASM cases,
  native CPU measurements, and 10 paired Solver-inclusive WallTime
  cases. Performance is observational, **not a fixed-percentage CI
  release gate**. Historical benchmark identities are preserved.
- Make source-aware CI routing avoid unrelated repeat builds and
  expensive measurements. Ordinary PRs are not an occasion to run
  every Qiskit 1.x/2.x installer matrix or the entire release
  wheel/sdist admission. Required `dev → main` Release-Ready
  continues to require complete cross-platform source and installed
  archive matrices, version checks and fail-closed policy tests.
- Report `INCONCLUSIVE_RESOURCE` or planned benchmark SKIP as
  **unverified coverage**, neither PASS nor a demonstrated wrong
  scientific verdict. Definite incorrect results, solver errors,
  missing case identities and invalid pinned source evidence still
  fail. An optional complete performance cohort must be requested
  separately.
- Correct Docker wheel builder to install `patchelf`; macOS repaired
  wheel runs with bundled GMP/MPFR dependencies.
- **Migration note:** removed `wmc_magnitude_tolerance`,
  `wmc_policy`, mutable `config.TOLERANCE` and deprecated Rust
  `check_equivalence_with_tolerances` entry points must be replaced
  by the documented per-call options. The old magnitude-defect and
  new distance thresholds are **not numerically interchangeable**;
  see [v0.14.0 migration](docs/development/v0140-migration.md).
  Printed Solver precision can yield a determinate numerical point
  estimate with a separate `unknown` printed-interval diagnostic.
  Do not call this a source-exact proof or claim complete Ganak
  internal-arithmetic certification.

**Released:** 2026-11-04 ([v0.14.0](https://github.com/PhysicsQoo/QuPRS/releases/tag/v0.14.0)).

Significant user-facing changes to QuPRS are summarized here. See
[GitHub Releases](https://github.com/PhysicsQoo/QuPRS/releases)
for published packages and release dates.

## 0.13.4 (2026-10-27)

### Scientific semantics and correctness
- Preserve supported OpenQASM 2 literal decimal-radian angles separately from symbolic multiples of pi in Rust PathSum/phase operations; prevent lossy rational-pi substitution of exact source values. Unsupported input remains fail-closed. Distinguish source-literal semantics from floating-point Qiskit parameters.
- Strengthen Rust gate semantics and QASM safety, including controlled phase, U2, SX, global-phase transport and unsupported-gate validation. Source-exact comparisons may legitimately differ from prior numerically approximated verdicts; approximate transpilation equivalence is a separate predicate, not strict equality.
- Add independent small matrix oracles, Graphstate16 source/provenance controls, QPE-focused tests, paper-corpus integrity checks and cross-backend solver/result regressions.

### WMC and solver reliability
- Expose independent, validated per-call WMC magnitude/phase numerical tolerances (public Python defaults 1e-8). Symbolic reduction tolerance remains independent. A smaller threshold does **not** certify exact mathematical equivalence.
- Add opt-in `wmc_policy="conservative"`: uncertified external floating WMC verdicts return `unknown` while retaining a numerical diagnostic; default `legacy` mode remains a numerical heuristic for compatibility.
- Separate Python/Rust Ganak and GPMC solver adapters, supervised error/result contracts, weighted-CNF representation, incompatible output and unsupported-solver rejection. No implicit cross-solver fallback.

### Performance and engineering
- Reduce redundant exact-angle rational arithmetic in the Rust hot path and reuse Python reduction coefficient work; retain the original Reduction-first Hybrid behavior and explicit Solver selection.
- Migrate CodSpeed Simulation to v5, verify the 5-shard/32-benchmark corpus, improve dev/native/benchmark gating, and add reproducible opt-in same-job walltime/RSS and cost-attribution diagnostics. CodSpeed simulated cycles and sampled process-tree RSS are **not** native solver-PID runtime or exact memory peaks.
- Improve source-first compatibility checks and scientific benchmark outcome reporting without adding a hosted-runner percentage regression hard gate.

### Compatibility and known limits
- Retain the v0.13.3 declared installation targets (Python 3.11–3.13, Qiskit 1.x, Linux x86_64/ARM64 and macOS 15+ x86_64/ARM64 wheel targets). Qiskit 2.x, Python 3.14, Ubuntu 26.04 and macOS 14 wheel support are not newly guaranteed.
- Legacy finite-tolerance WMC may accept near-identity but strictly inequivalent circuits. For proof-sensitive numerical WMC paths, request `wmc_policy="conservative"` and treat `unknown` as inconclusive. No general certified error enclosure for arbitrary external solver outputs is claimed.
- Some historical transpiled-QASM benchmark pairs, including Graphstate16, are extremely close in numerical projective distance yet not strictly equal as source-decimal operators. Strict and approximate outcomes must not be conflated.

## 0.13.3

### Fixed
- Fix a Rust `wmc_only` false-equivalence result when the trace CNF has no additional path variables but still contains constraints. Previously, a zero path-variable count could skip a necessary solver call and incorrectly mark inequivalent circuits (such as Identity versus X) as equivalent.

### Validation and release infrastructure
- Add Rust/Python regression tests for zero-path-variable WMC cases (Identity versus Identity, X and Z) with both Ganak and GPMC, including Qiskit operator oracles.
- Add a fail-closed `dev → main` Release-Ready gate. It requires the complete source correctness matrix, actual installed Wheel and sdist smoke tests, workflow parity and policy-negative checks before reporting success.
- Build and install candidate Wheels across Linux x86_64/ARM64 and macOS Intel/Apple Silicon for Python 3.11–3.13, plus clean sdist installs on Linux and macOS. Validate installed native extensions, Python metadata, solver selection and equivalence decisions.
- Extend Benchmark and Docker PR checks to target `dev` as well as `main`.

### Compatibility
- The prebuilt macOS Wheels remain targeted at macOS 15+; macOS 14 source-build evidence is documented separately. This is a clarification of existing packaging support, not a new minimum-version change in v0.13.3.

## 0.13.2

### Changed
- Upgrade the bundled Ganak solver from 2.5.2 to the pinned upstream 2.8.0 distribution, with verified archive and executable SHA256, architecture, and embedded-version diagnostics for supported platforms.
- Use Ganak complex floating-point weighted counting (`--mode=6`) while keeping GPMC independently configured with `-mode=1`.
- Parse complex and fractional weighted counts more defensively in Python and Rust; reject non-finite or malformed results and unsuccessful solver exits rather than treating them as valid counts.
- Defer redundant Python-side Ganak verification for Rust reduction-only and hybrid paths that do not invoke WMC. Rust still checks Ganak before actual WMC execution; Python WMC retains its validation.
- Add solver-format, numerical-boundary, provenance, and lazy-validation regression coverage. Document floating-point counting limitations in the README.
- Preserve binary64 weights across Rust-to-Ganak/GPMC DIMACS input via 17-significant-digit scientific notation, eliminating GPMC's nine-decimal input truncation; evaluate Python symbolic weights at explicit 113-bit precision.
- Align Python WMC decision thresholds with Rust's unrounded normalized-count and phase policies (1e-6 each), handle cancellation/zero/large counts without squared-magnitude overflow, and distinguish solver numerics from symbolic reduction tolerance.

### Compatibility and numerical notes
- No solver fallback between Ganak and GPMC is introduced. GPMC DIMACS decimal formatting is upgraded without changing its independent solver selection or WMC mode.
- Ganak mode 6 emits rounded complex counts; neither solver yields an exact-arithmetic equivalence certificate. Python WMC now shares Rust's 1e-6 normalized magnitude/phase thresholds, replacing Python's prior rounded-log decision rule. Near-boundary results require independent validation.
- Pre-release CI verified Python 3.11–3.13 on Linux x86_64/ARM64 and macOS Intel/Apple Silicon, Docker AMD64/ARM64, and the existing benchmark comparison gate. Consult the corresponding commit's GitHub Actions runs for exact evidence and runner details.

## Earlier releases

- [v0.13.1](https://github.com/PhysicsQoo/QuPRS/releases/tag/v0.13.1) and [older releases](https://github.com/PhysicsQoo/QuPRS/releases).
