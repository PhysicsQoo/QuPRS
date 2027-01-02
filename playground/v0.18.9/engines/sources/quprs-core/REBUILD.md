# QuPRS browser core — rebuild inputs (release candidate)

The original WASM and JS glue are unchanged. The workspace archive is exported from 583bb7f168ea85d10fef6d8cefed4646a65d21e7.

1. Extract quprs-core-workspace.tar.gz.
2. Obtain the shared native source archive (SHA256 85778b45993044e4b7978617d181c60c00e3045c28da6e7446d8cc6dd12db7b0) from the permanent release source delivery location; the proposed versioned source URL is https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.9/quprs-v0.18.9-source-only-candidate.tar.gz. Extract its nested quprs-native-rust-source-candidate.tar.gz (SHA256 540888ca321eb51a45a5410856bc9e8c6a0525a6589eacd8655f9f20b39f6063).
3. Run Python 3.12+ prepare_browser_core_vendor.py NATIVE.tar.gz browser-lock-source-supplement.zip quprs-core-source/rust/Cargo.lock NEW_OUTPUT_DIR. This verifies all registry sources without network or compilation.
4. Install Rust 1.101.0 with wasm32-unknown-unknown target and wasm-bindgen CLI 0.2.100. From the extracted project run (replace /absolute/vendor with the printed vendor path):

```sh
QUPRS_SOLVER_PROVISION=external RUSTFLAGS='-C link-arg=--max-memory=536870912' cargo build --locked --offline --manifest-path rust/Cargo.toml --release --target wasm32-unknown-unknown -p quprs-web --config 'source.crates-io.replace-with="vendored-sources"' --config 'source.vendored-sources.directory="/absolute/vendor"'
wasm-bindgen rust/target/wasm32-unknown-unknown/release/quprs_web.wasm --target web --out-dir web/pkg
```

The offline vendor reconstruction and target dependency graph have been checked; a rebuilt WASM is not asserted byte-identical and was not built by this packaging check. Rust toolchain notices and target registry notices are in the site license directory. GPMC, RaWMoCS and phase bridge retain their separate original source paths.


Current source: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.9/quprs-v0.18.9-source-only-candidate.tar.gz

SHA256: 85778b45993044e4b7978617d181c60c00e3045c28da6e7446d8cc6dd12db7b0

Rebuild and relink: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.9/quprs-v0.18.9-source-delivery.zip

GPMC retains historical byte-identical runtime and source evidence; RaWMoCS uses the current pinned reviewed distribution and corresponding source. Browser registry and toolchain notices are regenerated from verified current inputs; see core-target-notice-review.json. RaWMoCS notices and corresponding source: engines/rawmocs-v0.5.4/. Owner review pending.
