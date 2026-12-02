# Third-party notices and source delivery — QuPRS v0.18.2 candidate

QuPRS first-party MIT terms are in LICENSE.md; original attribution remains in NOTICE.md. Third-party terms are not replaced.

- QuPRS browser core: 44 registry normal-resolution components, with 93 original notice/toolchain files in licenses/quprs-core/. The target inventory is core-target-notice-review.json.
- Core source and offline reconstruction: engines/sources/quprs-core/REBUILD.md. Shared native source: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-only-candidate.tar.gz (SHA256 801983682aeb653989719fc6426f17d2523e62bd60e747f667113a1e2991f5d2).
- GPMC: engines/sources/gpmc-mpfr-browser-source.tar.gz. Phase bridge: engines/sources/quprs-phase-bridge/REBUILD.md.
- RaWMoCS: engines/rawmocs-v0.5.1/ retains the exact official binary, source and licenses.
- Cross-product source mapping: third-party-manifest.json and SOURCE_DELIVERY.md.

This is an internal packaging candidate, not a release authorization or final legal clearance.



## Corresponding source and relinking — QuPRS v0.18.2

QuPRS first-party MIT terms do not replace third-party license terms. The GNU numerical libraries are provided under their applicable upstream terms; the applicable GPL/LGPL license texts and copyright notices are in the distributed license files. Nothing in QuPRS's terms restricts modification of the LGPL-covered libraries or reverse engineering for debugging such modifications as permitted by the applicable license.

Matching source archive: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-only-candidate.tar.gz

SHA256: 801983682aeb653989719fc6426f17d2523e62bd60e747f667113a1e2991f5d2

Source inventory, reconstruction and relink instructions: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-delivery.zip

For separately rebuilt solver executables, set QUPRS_GANAK_PATH or QUPRS_GPMC_PATH to the user's own executable. Follow the source-delivery guide for the native Rust extension and platform-specific library inputs. Upstream license terms continue to apply.


## Emscripten browser runtime

GPMC/Phase use Emscripten 4.0.23. Original MIT/NCSA, musl, LLVM-family runtime and zlib port notices are included in licenses/emscripten-4.0.23/. The conservative notice inventory does not assert that every candidate is linked. See emscripten-runtime-notices.json for exact upstream identities, and engines/sources/emscripten-4.0.23/ for the pinned zlib port source and recipe. Original compiler source: https://github.com/emscripten-core/emscripten/tree/7a5d93b50f6a3a35e85a0d2fc9e667b8498e6aed.

The historical-third-party-manifest.json and source-relink-index.json retain prior evidence with original identities. Current hashes are in third-party-manifest.json and external-relink-delta.json.

The historical-third-party-manifest.json and source-relink-index.json retain prior evidence with original identities. Current hashes are in third-party-manifest.json and external-relink-delta.json.
