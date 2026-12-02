#!/usr/bin/env bash
set -euo pipefail
evidence="${QUPRS_PAIR_EVIDENCE:?}"
mkdir -p "$evidence"
source_path=rust/quprs/src/qasm.rs
assert_binary() {
  local expected="$1"
  local actual
  actual="$(python -c 'import QuPRS._pathsum_rust as m; print(m.__file__)')"
  test "$(realpath "$actual")" = "$(realpath "$(cat "$evidence/module-path.txt")")"
  test "$(sha256sum "$actual" | cut -d ' ' -f1)" = "$(sha256sum "$evidence/$expected.so" | cut -d ' ' -f1)"
}
activate() {
  cp "$evidence/$1.so" "$(cat "$evidence/module-path.txt")"
  assert_binary "$1"
}
case "${1:?}" in
build)
  test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
  test "$(git rev-parse HEAD:$source_path)" = "$(git rev-parse "$QUPRS_PARSER_BASE:$source_path")"
  test "$(git diff --name-only "$QUPRS_PARSER_BASE" HEAD | sort)" = "$(printf '%s\n' .github/workflows/codspeed.yml scripts/qasm_parser_pair_experiment.sh scripts/qasm_parser_pair_native.py test/test_qasm_parser_pair.py | sort)"
  git rev-parse HEAD "$QUPRS_PARSER_BASE" HEAD:"$source_path" > "$evidence/source-identity.txt"
  { uname -a; rustc -Vv; python -VV; python -m pip --version; } > "$evidence/toolchain.txt"
  python -m pip install --disable-pip-version-check 'maturin>=1.5,<2.0' 'pytest==8.4.2' 'pytest-codspeed==5.0.4'
  export VIRTUAL_ENV="$(dirname "$(dirname "$(command -v python)")")"
  maturin develop --locked --release
  python -m pip check
  actual="$(python -c 'import QuPRS._pathsum_rust as m; print(m.__file__)')"
  case "$actual" in "$GITHUB_WORKSPACE"/src/QuPRS/_pathsum_rust*.so) ;; *) echo "Unexpected editable extension: $actual" >&2; exit 1;; esac
  printf '%s\n' "$actual" > "$evidence/module-path.txt"
  cp "$actual" "$evidence/A.so"
  python -m pip freeze > "$evidence/A-freeze.txt"
  python -m pytest -q test/test_rust_qasm_fail_closed.py test/test_rust_qasm3_subset.py test/test_rust_global_phase_qasm_contract.py test/test_rust_qasm_cp_exact.py > "$evidence/A-semantic.txt"
  trap 'git restore -- "$source_path"' EXIT
  python - <<'PY'
from pathlib import Path
p = Path("rust/quprs/src/qasm.rs")
s = p.read_text()
old = "    let mut ops = Vec::new();"
new = "    let mut ops = Vec::with_capacity(source.lines().take(1024).count());"
assert s.count(old) == 1, "ambiguous parser allocation site"
p.write_text(s.replace(old, new, 1))
PY
  git diff -- "$source_path" > "$evidence/B-candidate.diff"
  test -s "$evidence/B-candidate.diff"
  maturin develop --locked --release
  python -m pip check
  cp "$actual" "$evidence/B.so"
  python -m pip freeze > "$evidence/B-freeze.txt"
  cmp "$evidence/A-freeze.txt" "$evidence/B-freeze.txt"
  if cmp -s "$evidence/A.so" "$evidence/B.so"; then echo 'Candidate binary did not change' >&2; exit 1; fi
  python -m pytest -q test/test_rust_qasm_fail_closed.py test/test_rust_qasm3_subset.py test/test_rust_global_phase_qasm_contract.py test/test_rust_qasm_cp_exact.py > "$evidence/B-semantic.txt"
  git restore -- "$source_path"
  trap - EXIT
  git diff --exit-code -- "$source_path"
  sha256sum "$evidence/A.so" "$evidence/B.so" > "$evidence/binaries.txt"
  sha256sum benchmarks/Feynman/{adder_8.qasm,gf2^4_mult.qasm,tof_3.qasm,vbe_adder_3.qasm} \
    benchmarks/Feynman/h,y,z,t,tdg,cx/{adder_8.qasm,gf2^4_mult.qasm,tof_3.qasm,vbe_adder_3.qasm} > "$evidence/fixtures.txt"
  activate A
  ;;
simulation)
  trap 'activate A' EXIT
  for position in A1 B A2; do
    variant=A; test "$position" != B || variant=B
    activate "$variant"
    export QUPRS_PARSER_POSITION="$position"
    export QUPRS_CODSPEED_EXPORT="$evidence/simulation-$position.json"
    python -m pytest -q test/test_qasm_parser_pair.py --codspeed -k "position_$position"
    test -s "$QUPRS_CODSPEED_EXPORT"
  done
  python scripts/qasm_parser_pair_native.py verify-simulation
  ;;
native)
  trap 'activate A' EXIT
  for position in A1 B A2; do
    variant=A; test "$position" != B || variant=B
    activate "$variant"
    python scripts/qasm_parser_pair_native.py measure "$position"
  done
  python scripts/qasm_parser_pair_native.py summarize
  ;;
*) exit 2;;
esac
