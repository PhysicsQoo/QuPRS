# Weighted model counting solver adapters

QuPRS supports the explicitly selected external weighted model counters
**GPMC** and **Ganak**, using separate adapters for their input grammars,
process invocation and printed complex-count parsing.

| Solver | Mode | Input weights | Precision |
| --- | --- | --- | --- |
| GPMC | `-mode=1` | Paired real/imaginary values | 30 decimal digits by default; `gpmc_precision_digits=90` is supported |
| Ganak | `--mode=6` | Signed complex-`i` values | Native solver printing precision (approximately nine significant digits) |

Select the solver with `tool_name="gpmc"` or `tool_name="ganak"`
when calling `check_equivalence`. An unknown solver name, missing
executable, failed launch, timeout, nonzero exit, conflicting count,
malformed output or nonfinite count cannot silently produce a valid
equivalence result. A failure never causes an implicit retry with
the other solver.

The Python and native Rust backends both honor an explicit
`QUPRS_GPMC_PATH` executable override. With an override, that path is
used as requested; a missing or failing executable is an error, not a
request to retry the packaged GPMC or Ganak. The packaged executable
comes from the GPMC source pinned by the repository submodule Gitlink;
`branch` in `.gitmodules` is a checkout preference, not an immutable
version identifier. An override is not thereby certified as the pinned
binary. For source and artifact attribution, record the actual executable
SHA-256, platform/architecture, selected command arguments and source
commit separately. An upstream/source commit alone does not prove an
installed binary has identical bytes or numerical behavior.

Python uses `QuPRS.utils.solver_adapter` for typed solver capabilities,
result parsing, and scoped optional adapter registration. Native Rust uses
a separate solver-adapter interface; neither backend automatically routes
through a newly registered Python adapter. These extension mechanisms
do not imply that arbitrary third-party solvers are supported by the
public verification API.

Weighted complex counts are numerical observations, not general
source-exact equivalence certificates. Both public backends apply the
documented projective-distance classifier to finite counts; printed
precision diagnostics remain separate from the operational verdict.
See [WMC numerical tolerance](wmc-numerical-tolerance.md) and
[WMC evidence policy](wmc-evidence-policy.md).

## Opt-in pinned GPMC CLI release for source builds

QuPRS source builds ordinarily compile GPMC from the checked-out source.
To test the independently published PhysicsQoo GPMC v1.0.0 CLI without a
GPMC source checkout, set `QUPRS_GPMC_RELEASE=v1.0.0` before `maturin develop`.
The build downloads and verifies a fixed per-platform archive SHA-256, source
commit, embedded executable checksum, platform and provenance. A verified
archive is cached for repeat/offline builds. This is a **build-time** option;
installed QuPRS does not fetch solver executables during verification.

Alternatively, run `python scripts/install_gpmc_release.py` and pass the
printed executable location through `QUPRS_GPMC_PATH` when using an existing
installation. Explicit overrides remain authoritative and must not silently
fall back to another solver.

These CLI artifacts require compatible system-provided GMP/GMPXX, MPFR and
other shared libraries. Linux targets use an AlmaLinux 8 / glibc 2.28 baseline
and specific library sonames; macOS binaries are not notarized or independently
certified on clean macOS 15 hosts; Windows binaries require matching MSYS2
runtime DLLs. Release SHA verification does not by itself prove runtime
portability. The existing bundled source-build path remains the default.

## RaWMoCS release admission and repeated CI

The optional `rawmocs` solver uses the official Python API on the Python
backend and the native library on the Rust backend. The latter requires
the `rawmocs-native` build feature. GPMC remains the default solver.
The unified release pin covers the registry crate, official Python source
distribution and browser WASM assets.

The existing **RaWMoCS version admission** workflow always checks the
offline version and update contracts before choosing its admission mode:

- `OFFLINE`: only the independent version-contract checks are needed.
- `FULL`: verify official assets, run the native registry test, build and
  install the official Python source and optional QuPRS wheel, and run the
  installed API and default-backend tests.
- `REUSED_FULL`: reuse a completed full admission from the same PR and base
  with source-irrelevant differences. The previous run must contain actual
  successful asset, native and installed-Python steps; a green offline or
  reused job alone is not sufficient.

Reused evidence identifies the original measured commit and run. It is
not a fresh measurement on the current commit. Changed admission inputs,
missing or ambiguous evidence, and an unavailable evidence query require
fresh full validation. Explicit manual release refresh remains separate:
an unchanged version needs no build unless full validation is requested.
The browser integration remains owned by Website CI; the full platform
and release artifact checks are not replaced by this scoped admission.

For the current [pinned RaWMoCS release](../../scripts/web/rawmocs-release.json), the official Python wheels are CPython 3.12 only
(Linux x86_64/ARM64 and macOS Intel/ARM64). This is separate from QuPRS's
own Python compatibility and its Rust-native solver capability. The
version pin includes the four wheels, their corresponding-source
archives and reviewed distribution manifest. Full version admission
replays the official Linux x86_64 wheel against the same installed
QuPRS FFI used for source-distribution tests, without another QuPRS
build. The other platform wheel identities are checked against the
upstream release metadata and review; QuPRS consumer replay on those
platforms is a separate qualification, not implied by this Linux test.

### QuPRS release artifact qualification

The shared release wheel builder explicitly enables `rawmocs-native` and
tests the installed wheel under Python 3.11–3.14 without the Python
`rawmocs` module. The CPython 3.12 consumer on each supported Linux/macOS
platform then installs the exact official upstream wheel and exercises
both public backends. Source-install qualification enables the same
feature explicitly; ordinary source builds retain the opt-in contract
(`pip install . --config-settings="build-args=--features rawmocs-native"`).
This does not change the default GPMC solver or force installation of
the optional upstream Python package. The candidate is for qualification
only: tag publication is blocked until the QuPRS wheel's own native
corresponding-source and exact-artifact redistribution review is complete.

The sdist producer seals the extracted archive's Cargo lock using the
exact repository lock as its resolution seed. The packaged workspace may
drop unrelated members, but it cannot introduce a new package identity
or alter the pinned RaWMoCS crate checksum. Both default and native
feature metadata must resolve under `--locked --offline` before the
archive is uploaded. Consumers retain `--locked`; no consumer-side
dependency update is permitted by the release gate.

Installed release smoke follows the native numeric scalar transport contract:
finite Qiskit scalar phase has the exact RR `equivalent*` label and preserves
projective WMC semantics (with genuine non-equivalence and unbound controls).
The macOS builder isolates Homebrew include/link flags from the private
vendored GMP/MPFR build; the C bridge retains pkg-config discovery and
CMake retains a scoped prefix. Each candidate platform build records wheel
and native-member SHA256 plus dynamic linkage inventory before artifact
upload. Linkage inventory alone does not establish corresponding-source,
relinkability or redistribution authorization; the tag HOLD remains.

### Release CI ownership and distribution evidence

Native source CI owns comprehensive pytest. The shared wheel builder
produces exactly one cp311-abi3 wheel per platform and records binary
linkage; the separate 16 installed-wheel slots retain their representative
functional and ABI checks, including the four CP312 official API replays.
Ganak's finite scalar WMC smoke uses a quarter-turn representable at its
printed precision; arbitrary 0.25 rad remains covered by RR and the
high-precision GPMC/RaWMoCS WMC arms. No solver tolerance is changed.
The sealed sdist producer creates one shared checksum-verified Rust source
candidate containing the exact sdist and vendored registry packages,
including GMP/MPFR source and notices. This is not a complete corresponding
source approval: exact wheel binding, system/external binary sources,
build replay and a modified-library relink remain mandatory, as does
owner approval. Tag publication remains blocked.

The shared sealed-sdist producer prepares a compact, checksum-bound registry
notice payload once. Each platform wheel builder consumes that same-run
payload, bound to the exact source tree, and adds notices to the wheel before
the final native inventory and installed smoke. Original members other than
METADATA and RECORD remain byte-identical. Every RECORD entry is verified
before and after repacking, and the receipt binds original and final wheel
SHA256, registry source archive and native-member digests. This is a
registry-notice candidate only, not complete distribution authorization.
System shared libraries, external solver sources, Rust toolchain notices,
relink evidence and exact-artifact approval remain required.
