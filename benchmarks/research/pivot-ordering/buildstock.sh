set -e
mkdir -p p7/cases
cargo build --locked --offline --release --manifest-path hybrid/rust/Cargo.toml -p quprs --features research-factored-e2e,rawmocs-native --example dag_corpus_hybrid >p7/stock.log 2>&1
cp hybrid/rust/target/release/examples/dag_corpus_hybrid p6/original
TURN_FIXTURES="$PWD/p7/cases" cargo test --offline --locked --release --manifest-path hybrid/rust/Cargo.toml -p quprs --features research-factored-e2e,rawmocs-native --lib turn_oracle >p7/tests.log 2>&1
