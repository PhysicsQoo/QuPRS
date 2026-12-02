# QuPRS v0.18.2 — Corresponding source and recipient rebuild instructions

Source archive: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-only-candidate.tar.gz

SHA256: 801983682aeb653989719fc6426f17d2523e62bd60e747f667113a1e2991f5d2

The original component-specific licenses remain in the supplied source trees and the binary distribution. The first-party MIT license does not alter the third-party terms. The source archive and this guide must remain available to recipients. The source-only files retain their original licenses; full GPLv2 texts are mapped in external-relink-route.json and original notices are retained inside the source archive.

## Native source reconstruction

Use Python 3.12 or newer. After verifying the above hash, run:

    python prepare_external_relink_sources.py quprs-v0.18.2-source-only-candidate.tar.gz NEW_OUTPUT

The script verifies the archived exact source and reconstructs the nine upstream source trees, thirteen gitlinks, historical platform source inputs and local CMake dependency file. All moving FetchContent refs are disabled. It does not build executables or use network access.

## Ganak recipient relink

Build the desired (including user-modified) GMP/MPFR libraries and FLINT 3.2.0-rc1 in a writable prefix. Use the archived platform inputs and original upstream build recipes listed in source-relink-index.json. For Linux the original build used Ubuntu GMP 6.3.0+dfsg-2ubuntu6.1, MPFR 4.2.1-1build1.1, static zlib 1.3 (both historical distro source candidates are included; prior evidence favors ubuntu2.2) and GCC 13.3.0. For macOS use the platform's historical GMP/MPFR inputs and zlib 1.3.1 source. Compile static archives in the prefix; configure FLINT using the chosen GMP/MPFR prefix, retaining its original sources. Ensure PKG_CONFIG_PATH and CMAKE_PREFIX_PATH select the desired library prefix and check the generated linker command contains those static archives. On Linux:

    export PKG_CONFIG_PATH=/absolute/prefix/lib/pkgconfig
    cmake -S NEW_OUTPUT/solvers/ganak -B ganak-build -C NEW_OUTPUT/ganak-local-dependencies.cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DSTATIC_BINARY=ON -DENABLE_TESTING=OFF -DCMAKE_PREFIX_PATH=/absolute/prefix
    cmake --build ganak-build --target ganak-bin --parallel
    export QUPRS_GANAK_PATH="$PWD/ganak-build/ganak"

Use the same local source paths on macOS; omit full Linux static system linking (STATIC_BINARY=OFF). Original archived trees have no Git metadata; the rebuilt program may report a missing upstream Git hash. Do not forge that identity; QuPRS explicit executable override supports user-built versions with diagnostics.

## GPMC recipient route

The wheel ships GPMC with separately bundled GMP/GMPXX/MPFR libraries. To create a replacement executable, use the archived exact GPMC source, explicitly select the desired headers and libraries and build gpmc-bin:

    cmake -S NEW_OUTPUT/solvers/gpmc -B gpmc-build -DCMAKE_BUILD_TYPE=Release -DGPMC_STATIC_BUILD=ON -DGPMC_GMP_INCLUDE_DIR=/absolute/prefix/include -DGPMC_GMPXX_INCLUDE_DIR=/absolute/prefix/include -DGPMC_MPFR_INCLUDE_DIR=/absolute/prefix/include -DGPMC_GMP_LIBRARY=/absolute/prefix/lib/libgmp.a -DGPMC_GMPXX_LIBRARY=/absolute/prefix/lib/libgmpxx.a -DGPMC_MPFR_LIBRARY=/absolute/prefix/lib/libmpfr.a
    cmake --build gpmc-build --target gpmc-bin --parallel
    export QUPRS_GPMC_PATH="$PWD/gpmc-build/gpmc"

For the native Rust extension use the nested native-source/REBUILD.md, locked Cargo vendor sources and the applicable platform library source inputs. The existing native witness covers Linux x64 vendored MPFR. Browser sources are supplied in the versioned Playground, including core workspace and lock-source supplement. The shared native archive is also the base for reconstructing the Browser core vendor directory.

## Engineering evidence scope

The current source reconstruction (9 repositories and 13 gitlinks) and Browser offline target resolution succeeded. The configure and external modified-library runtime witness below are historical, not newly executed for this version. A Linux x64 test-only modified MPFR 4.2.1 witness with FLINT 3.2.0-rc1 rebuilt Ganak and GPMC, observed the runtime marker and matched the original WMC outputs. See external-modified-mpfr-witness.json. This is not a claim of historical byte-for-byte reproduction or an all-platform modified-library runtime test. The source and guide URLs are proposed immutable release locations; this candidate is not authorization to publish.


## Historical evidence reuse scope

The external-modified-mpfr-witness.json, external-relink-route.json and source-relink-index.json are preserved from v0.18.0 with their original tree and source identities. The historical source SHA256 is 7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8. The new external-relink-delta.json proves identical external binaries on four platforms and unchanged retained source and recipe members. It does not assert an additional external runtime relink test or historical byte-for-byte rebuild. The current representative Linux x64 native MPFR relink is recorded separately in relink-witness.json. The current source reconstruction script changes only its source/tree/count pins. Explicit current release-owner review is still required.


## Historical evidence reuse scope

The external-modified-mpfr-witness.json, external-relink-route.json and source-relink-index.json are preserved from v0.18.1 with their original identities. The signed intermediate delta is replayed; the original runtime witness belongs to v0.18.0 (tree 751768f295a7f7fae2861eb189cf384c5a1e5551, source 7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8). The historical source SHA256 is a57b57ae068f214966f380592bf06f3082dae7994b4ffc095bb15a8b883ac767. The new external-relink-delta.json proves identical external binaries on four platforms and unchanged retained source and recipe members. It does not assert an additional external runtime relink test or historical byte-for-byte rebuild. The current representative Linux x64 native MPFR relink is recorded separately in relink-witness.json. The current source reconstruction script changes only its source/tree/count pins. Explicit current release-owner review is still required.
