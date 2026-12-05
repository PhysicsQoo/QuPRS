# QuPRS browser core — rebuild inputs (release candidate)

The original WASM and JS glue are unchanged. The workspace archive is exported from 352329d70ee59732a8b4bec12856121ccdd2d268.

1. Extract quprs-core-workspace.tar.gz.
2. Obtain the shared native source archive (SHA256 5663c29ce0bd3e6b0038cf66d3cae0801a7df107fac459f466d2e2818da4065f) from the permanent release source delivery location; the proposed versioned source URL is https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.5/quprs-v0.18.5-source-only-candidate.tar.gz. Extract its nested quprs-native-rust-source-candidate.tar.gz (SHA256 cb1c5fbfde5275239baefc4e8f2333661d3a1a54d85c22b0befb331117e03f60).
3. Run Python 3.12+ prepare_browser_core_vendor.py NATIVE.tar.gz browser-lock-source-supplement.zip quprs-core-source/rust/Cargo.lock NEW_OUTPUT_DIR. This verifies all registry sources without network or compilation.
4. Install Rust 1.100.1 with wasm32-unknown-unknown target and wasm-bindgen CLI 0.2.100. From the extracted project run (replace /absolute/vendor with the printed vendor path):

```sh
QUPRS_SOLVER_PROVISION=external RUSTFLAGS='-C link-arg=--max-memory=536870912' cargo build --locked --offline --manifest-path rust/Cargo.toml --release --target wasm32-unknown-unknown -p quprs-web --config 'source.crates-io.replace-with="vendored-sources"' --config 'source.vendored-sources.directory="/absolute/vendor"'
wasm-bindgen rust/target/wasm32-unknown-unknown/release/quprs_web.wasm --target web --out-dir web/pkg
```

The offline vendor reconstruction and target dependency graph have been checked; a rebuilt WASM is not asserted byte-identical and was not built by this packaging check. Rust toolchain notices and target registry notices are in the site license directory. GPMC, RaWMoCS and phase bridge retain their separate original source paths.


Current source: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.5/quprs-v0.18.5-source-only-candidate.tar.gz

SHA256: 5663c29ce0bd3e6b0038cf66d3cae0801a7df107fac459f466d2e2818da4065f

Rebuild and relink: https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.5/quprs-v0.18.5-source-delivery.zip

Retained third-party runtime and notices are historical evidence; current offline source and target resolution are recorded separately. Owner review pending.
