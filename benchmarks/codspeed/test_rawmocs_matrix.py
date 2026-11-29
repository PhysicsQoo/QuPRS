"""Production solver-inclusive Simulation, additive stable case IDs.

The same fixture/strategy/method/backend is used for both solver arms.
GPMC subprocess tracking is mandatory; RaWMoCS runs through its actual API.
This is end-to-end verifier CPU, not an isolated same-CNF solver speedup.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

from QuPRS import check_equivalence

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "MQTBench"
PIN = json.loads((ROOT / "scripts/web/rawmocs-release.json").read_text())
BACKEND = os.environ.get("QUPRS_RAWMOCS_MATRIX_BACKEND", "rust")
EXTENDED = os.environ.get("QUPRS_RAWMOCS_MATRIX_EXTENDED") == "1"
ARMS = ("gpmc", "rawmocs")
QASM = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n'

# The small WMC-only controls are already covered by the production API gate.
# Positive MQT cases are a first candidate for bounded recurring admission.
SHORT = (
    ("t1_neq", None, "Difference", False, "wmc_only", "not_equivalent"),
    ("hh1_eq", None, "Difference", False, "wmc_only", "equivalent"),
    ("vqe4", "vqe_nativegates_ibm_qiskit_opt0_4.qasm",
     "proportional", False, "hybrid", "positive"),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm",
     "proportional", True, "hybrid", "positive"),
)
LONG = (
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm",
     "proportional", False, "hybrid", "positive"),
    ("qft16", "qft_nativegates_ibm_qiskit_opt0_16.qasm",
     "proportional", True, "hybrid", "positive"),
)
CASES = SHORT + LONG if EXTENDED else SHORT


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inputs(case):
    name, filename, _, reverse, _, _ = case
    if filename is None:
        left = QASM + ("t q[0];\n" if name == "t1_neq" else "h q[0];\nh q[0];\n")
        right = QASM
        return left, right, [sha(left.encode()), sha(right.encode())]
    left, right = FIXTURES / filename, FIXTURES / "h,ry,rz,cx" / filename
    if reverse:
        left, right = right, left
    return str(left), str(right), [sha(left.read_bytes()), sha(right.read_bytes())]


def evidence_path():
    return Path(os.environ["RUNNER_TEMP"]) / "rawmocs-matrix.jsonl"


@pytest.mark.parametrize("case,solver", [
    pytest.param(case, solver, id=f"{case[0]}-{solver}-{BACKEND}")
    for case in CASES for solver in ARMS
])
def test_rawmocs_solver_inclusive_matrix(benchmark, case, solver):
    name, _, strategy, reverse, method, expected = case
    assert BACKEND in {"rust", "python"}
    left, right, hashes = inputs(case)
    # Explicit request; no RR-only or failed Solver invocation counts.
    # Bounded ordinary cohort; instrumented elapsed time is not native time.
    result = benchmark(
        check_equivalence, left, right, backend=BACKEND, tool_name=solver,
        method=method, strategy=strategy, gpmc_precision_digits=30,
        rr_tolerance=1e-10, approximate_distance_tolerance=1e-8,
        wmc_phase_tolerance=1e-8,
        timeout=120 if EXTENDED else 30,
    )
    verdict = str(result.equivalent)
    assert result.tool_name == solver and result.wmc_solver_invoked, (name, solver, verdict)
    assert verdict in ({"equivalent", "equivalent*"} if expected == "positive" else {expected})
    row = {
        "case_id": name, "solver": solver, "backend": BACKEND,
        "method": method, "strategy": strategy, "reverse": reverse,
        "source_sha256": hashes, "verdict": verdict, "solver_invoked": True,
        "requested_gpmc_digits": 30, "rawmocs_version": PIN["version"],
        "rawmocs_revision": PIN["revision"],
        "requested_rr_tolerance": 1e-10, "requested_distance_tolerance": 1e-8,
        "requested_phase_tolerance": 1e-8,
        "precision_reason": str(result.wmc_precision_reason),
        "scope": "solver_inclusive_end_to_end_simulation",
    }
    benchmark.extra_info.update(row)
    with evidence_path().open("a", encoding="utf-8") as out:
        out.write(json.dumps(row, sort_keys=True) + "\n")


def audit():
    rows = [json.loads(line) for line in evidence_path().read_text().splitlines()]
    expected = {(c[0], s) for c in CASES for s in ARMS}
    assert len(rows) == len(expected)
    actual = {(r["case_id"], r["solver"]): r for r in rows}
    assert actual.keys() == expected
    for case in CASES:
        g, r = (actual[(case[0], solver)] for solver in ARMS)
        for key in ("source_sha256", "backend", "method", "strategy", "reverse",
                    "verdict", "requested_gpmc_digits", "requested_rr_tolerance",
                    "requested_distance_tolerance", "requested_phase_tolerance"):
            assert g[key] == r[key], (case[0], key, g[key], r[key])
        assert g["solver_invoked"] and r["solver_invoked"]
    print(f"RAWMOCS_MATRIX_PAIRED_PASS {BACKEND} {len(rows)}")


if __name__ == "__main__":
    assert sys.argv[1:] == ["--audit"]
    audit()
