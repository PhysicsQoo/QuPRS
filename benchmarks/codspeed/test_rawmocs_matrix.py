"""Production solver-inclusive Simulation, additive stable case IDs.

The same fixture/strategy/method/backend is used for every selected solver arm.
Ganak is restricted to two small shared WMC reference controls.
GPMC subprocess tracking is mandatory; RaWMoCS runs through its actual API.
This is end-to-end verifier CPU, not an isolated same-CNF solver speedup.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time

import pytest

from QuPRS import check_equivalence

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "MQTBench"
PIN = json.loads((ROOT / "scripts/web/rawmocs-release.json").read_text())
COHORT = os.environ.get("QUPRS_RAWMOCS_MATRIX_BACKEND", "rust")
BACKEND = {"rust-api": "rust", "python-fair": "python"}.get(COHORT, COHORT)
EXTENDED = os.environ.get("QUPRS_RAWMOCS_MATRIX_EXTENDED") == "1"
ARMS = ("gpmc", "rawmocs")
FAIRNESS = os.environ.get("QUPRS_CODSPEED_FAIRNESS_PILOT") == "1"
FAIR_ARMS = ("gpmc", "ganak", "rawmocs")
FAIR_CONTROLS = {"hh1_eq", "t1_neq"}
QASM = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n'

# The small WMC-only controls are already covered by the production API gate.
# Positive MQT cases are a first candidate for bounded recurring admission.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.case_registry import (
    RAWMOCS_MATRIX_SHORT as SHORT, RAWMOCS_MATRIX_LONG as LONG,
    RAWMOCS_MATRIX_FAIR, RAWMOCS_GROVER2_INPUTS,
)
from benchmarks.codspeed.outcome import expected_outcome
from benchmarks.codspeed.ci_shard_plan import duration_us

CASES = RAWMOCS_MATRIX_FAIR if FAIRNESS else (SHORT + LONG if EXTENDED else SHORT)
def arms(case):
    return FAIR_ARMS if FAIRNESS and case[0] in FAIR_CONTROLS else ARMS


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inputs(case):
    name, filename, _, reverse, _, _ = case
    if name == "grover2":
        left, right = RAWMOCS_GROVER2_INPUTS
        return left, right, [sha(left.encode()), sha(right.encode())]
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
    pytest.param(case, solver, id=f"{case[0]}-{solver}-{BACKEND}" +
                 ("-fair-v3-wheel" if FAIRNESS and COHORT == "python-fair" and solver == "rawmocs"
                  else "-fair-v2" if FAIRNESS else ""))
    for case in CASES for solver in arms(case)
])
def test_rawmocs_solver_inclusive_matrix(codspeed_benchmark, case, solver):
    benchmark = codspeed_benchmark
    name, _, strategy, reverse, method, expected = case
    assert BACKEND in {"rust", "python"}
    left, right, hashes = inputs(case)
    wheel_sha = None
    if COHORT == "python-fair" and solver == "rawmocs":
        import rawmocs._native as native
        receipt = json.loads((Path(os.environ["RUNNER_TEMP"]) / "rawmocs-wheel-receipt.json").read_text())
        assert receipt["sha"] == os.environ["HEAD_SHA"]
        assert receipt["version"] == PIN["version"] and receipt["revision"] == PIN["revision"]
        assert receipt["wheel_sha256"] == PIN["assets"][receipt["name"]]["sha256"]
        assert receipt["native_sha256"] == sha(Path(native.__file__).read_bytes())
        wheel_sha = receipt["wheel_sha256"]
    # Record scheduling elapsed separately from CodSpeed's CPU metric.
    started = time.monotonic()
    result = benchmark(
        check_equivalence, left, right, backend=BACKEND, tool_name=solver,
        method=method, strategy=strategy, gpmc_precision_digits=30,
        rr_tolerance=1e-10, approximate_distance_tolerance=1e-8,
        wmc_phase_tolerance=1e-8,
        timeout=120 if EXTENDED and not FAIRNESS else 30,
    )
    elapsed_us = duration_us(time.monotonic() - started)
    verdict = str(result.equivalent)
    assert result.tool_name == solver, (name, solver, verdict)
    invoked = result.wmc_solver_invoked
    classification = expected_outcome(verdict, expected, invoked, require_solver=True)
    row = {
        "case_id": name, "solver": solver, "backend": BACKEND,
        "method": method, "strategy": strategy, "reverse": reverse,
        "source_sha256": hashes, "verdict": verdict, "solver_invoked": invoked,
        "requested_gpmc_digits": 30, "rawmocs_version": PIN["version"],
        "rawmocs_revision": PIN["revision"],
        "requested_rr_tolerance": 1e-10, "requested_distance_tolerance": 1e-8,
        "requested_phase_tolerance": 1e-8,
        "precision_reason": str(result.wmc_precision_reason),
        "scope": "solver_inclusive_end_to_end_simulation",
        "classification": classification,
        "completed_solve_sample": classification == "EXPECTED_VERDICT",
        "scheduling_elapsed_us": elapsed_us,
        "fairness_pilot": FAIRNESS,
        "rawmocs_wheel_sha256": wheel_sha,
        "printed_verdict": getattr(result, "wmc_printed_verdict", None),
        "print_resolution_distance": getattr(result, "wmc_print_resolution_distance", None),
        "timeout_seconds": 120 if EXTENDED and not FAIRNESS else 30,
    }
    benchmark.extra_info.update(row)
    with evidence_path().open("a", encoding="utf-8") as out:
        out.write(json.dumps(row, sort_keys=True) + "\n")


def audit():
    rows = [json.loads(line) for line in evidence_path().read_text().splitlines()]
    expected = {(c[0], s) for c in CASES for s in arms(c)}
    assert len(rows) == len(expected)
    actual = {(r["case_id"], r["solver"]): r for r in rows}
    assert actual.keys() == expected
    for case in CASES:
        g = actual[(case[0], "gpmc")]
        for solver in arms(case):
            r = actual[(case[0], solver)]
            for key in ("source_sha256", "backend", "method", "strategy", "reverse",
                        "requested_gpmc_digits", "requested_rr_tolerance",
                        "requested_distance_tolerance", "requested_phase_tolerance",
                        "timeout_seconds", "fairness_pilot"):
                assert g[key] == r[key], (case[0], key, g[key], r[key])
            assert r["backend"] == BACKEND
            classification = expected_outcome(r["verdict"], case[-1], r["solver_invoked"], require_solver=True)
            assert r["classification"] == classification
            assert r["completed_solve_sample"] is (classification == "EXPECTED_VERDICT")
            assert type(r["scheduling_elapsed_us"]) is int and r["scheduling_elapsed_us"] >= 0
            if g["completed_solve_sample"] and r["completed_solve_sample"]:
                assert g["verdict"] == r["verdict"], (case[0], solver, g["verdict"], r["verdict"])
    completed = sum(r["completed_solve_sample"] for r in rows)
    print(f"RAWMOCS_MATRIX_EVIDENCE_PASS {BACKEND} {len(rows)} completed={completed} incomplete={len(rows)-completed}")


if __name__ == "__main__":
    assert sys.argv[1:] == ["--audit"]
    audit()
