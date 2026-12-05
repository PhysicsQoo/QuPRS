#!/usr/bin/env bash
set -euo pipefail
d=benchmarks/codspeed/dag_qwalk
out=dag-qwalk-evidence
bin=./rust/target/release/examples/dag_qwalk_hybrid
sha256sum -c <<EOF
bc8bb94625bf2c967eea710a643a557e79271ad2bc3b9ac6fac820899080ef99  $d/left.qasm
e239f55089cb915fdd7185607bf2e38869415e8237d94782c51ea825ec4b5529  $d/right.qasm
EOF
printf 'options:\n  max-time: "8s"\nbenchmarks:\n' > dag-qwalk.generated.yml
printf 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\nh q[0];\nh q[0];\n' > "$out/known-inverse.qasm"
printf 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n' > "$out/known-id.qasm"
DAG_KNOWN_EQ=1 DAG_EXPECT_ACTUAL=flat QUPRS_RESEARCH_ENCODER=factored \
  "$bin" rawmocs "$out/known-inverse.qasm" "$out/known-id.qasm" > "$out/eq-control.txt"
for solver in gpmc rawmocs; do
  for arm in flat factored; do
    tag="$arm-$solver"
    DAG_PREFLIGHT=1 DAG_EXPECT_ACTUAL="$arm" QUPRS_RESEARCH_ENCODER="$arm" \
      "$bin" "$solver" "$d/left.qasm" "$d/right.qasm" > "$out/$tag.preflight.txt" 2>&1
    grep -Fx 'DAG_CHECK not_equivalent solver_invoked=true' "$out/$tag.preflight.txt"
    printf '#!/bin/sh\nexport QUPRS_RESEARCH_ENCODER=%s DAG_EXPECT_ACTUAL=%s\nexec %s %s %s %s > %s/%s.measured.txt 2>&1\n' \
      "$arm" "$arm" "$bin" "$solver" "$d/left.qasm" "$d/right.qasm" "$out" "$tag" > "$out/$tag.sh"
    chmod +x "$out/$tag.sh"
    printf '  - name: "qwalk5-hybrid/%s"\n    exec: "./%s/%s.sh"\n' "$tag" "$out" "$tag" >> dag-qwalk.generated.yml
  done
done
cp dag-qwalk.generated.yml "$out/exec.yml"
