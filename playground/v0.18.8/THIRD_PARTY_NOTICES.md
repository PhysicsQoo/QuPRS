

Current source: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.8/quprs-v0.18.8-source-only-candidate.tar.gz

SHA256: 5a41d3abc56b39064bbbb89b5744b35642f76becb1bb6dfe1c15f367b99b7538

Rebuild and relink: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.8/quprs-v0.18.8-source-delivery.zip

GPMC retains historical byte-identical runtime and source evidence; RaWMoCS uses the current pinned reviewed distribution and corresponding source. Browser registry and toolchain notices are regenerated from verified current inputs; see core-target-notice-review.json. RaWMoCS notices and corresponding source: engines/rawmocs-v0.5.4/. Owner review pending.


## Historical notice material (v0.18.0)

The following retained text describes the signed historical release.

# Third-party notices and source delivery — QuPRS v0.18.0 candidate

QuPRS first-party MIT terms are in LICENSE.md; original attribution remains in NOTICE.md. Third-party terms are not replaced.

- QuPRS browser core: 44 registry normal-resolution components, with 93 original notice/toolchain files in licenses/quprs-core/. The target inventory is core-target-notice-review.json.
- Core source and offline reconstruction: engines/sources/quprs-core/REBUILD.md. Shared native source: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.0/quprs-v0.18.0-source-only-candidate.tar.gz (SHA256 7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8).
- GPMC: engines/sources/gpmc-mpfr-browser-source.tar.gz. Phase bridge: engines/sources/quprs-phase-bridge/REBUILD.md.
- RaWMoCS: engines/rawmocs-v0.5.1/ retains the exact official binary, source and licenses.
- Cross-product source mapping: third-party-manifest.json and SOURCE_DELIVERY.md.

This is an internal packaging candidate, not a release authorization or final legal clearance.



## Corresponding source and relinking — QuPRS v0.18.0

QuPRS first-party MIT terms do not replace third-party license terms. The GNU numerical libraries are provided under their applicable upstream terms; the applicable GPL/LGPL license texts and copyright notices are in the distributed license files. Nothing in QuPRS's terms restricts modification of the LGPL-covered libraries or reverse engineering for debugging such modifications as permitted by the applicable license.

Matching source archive: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.0/quprs-v0.18.0-source-only-candidate.tar.gz

SHA256: 7fc15a869186fdf1305cbfb11c4b51dbbdcab2b5fceeb5b887360728bb8e97a8

Source inventory, reconstruction and relink instructions: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.0/quprs-v0.18.0-source-delivery.zip

For separately rebuilt solver executables, set QUPRS_GANAK_PATH or QUPRS_GPMC_PATH to the user's own executable. Follow the source-delivery guide for the native Rust extension and platform-specific library inputs. Upstream license terms continue to apply.


## Emscripten browser runtime

GPMC/Phase use Emscripten 4.0.23. Original MIT/NCSA, musl, LLVM-family runtime and zlib port notices are included in licenses/emscripten-4.0.23/. The conservative notice inventory does not assert that every candidate is linked. See emscripten-runtime-notices.json for exact upstream identities, and engines/sources/emscripten-4.0.23/ for the pinned zlib port source and recipe. Original compiler source: https://github.com/emscripten-core/emscripten/tree/7a5d93b50f6a3a35e85a0d2fc9e667b8498e6aed.
