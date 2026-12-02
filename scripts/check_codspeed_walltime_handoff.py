#!/usr/bin/env python3
"""Transfer semantic coverage, not WallTime metrics, to the existing HEAD build.

During the overlap run compare exact HEAD verdicts with the original paired
WallTime report. Future manual-only WallTime runs can still supply that report.
No base build, performance inference, or new solver implementation here.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.case_registry import (
    ALL_WALLTIME_CASES, ALL_WALLTIME_CASE_IDS, QASM261_WALLTIME_CASE_IDS,
    GANAK_PRECISION_LIMIT_CASES,
)

EQ = {"equivalent", "equivalent*"}
PREFIX = "QUPRS_WALLTIME_RESULT "


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def qualify(row, case, oracle):
    name, _, _, solver, _, backend, *methods = case
    method = methods[0] if methods else "hybrid"
    assert row["solver_invoked"] is True and row["solver"] == solver, name
    assert row["method"] == method, name
    assert row["effective_rr_tolerance"] == 1e-10
    assert row["effective_distance_tolerance"] == 1e-8
    assert row["effective_phase_tolerance"] == 1e-8
    if name in QASM261_WALLTIME_CASE_IDS:
        assert row["verdict"] == "not_equivalent", name
        assert row["qasm_corpus"] == "qiskit-2.6.1-opt0"
        assert row["pair_variant"] == "random_rotation"
        assert row["effective_gpmc_digits"] == 90
        assert row["precision_contract"] == "public_per_call_pinned"
        return "EXPECTED_SOURCE_NEGATIVE"
    assert row["effective_gpmc_digits"] == 30
    assert row["qasm_corpus"] == "historical" and row["pair_variant"] == "transpiled"
    if row["verdict"] in EQ:
        return "PASS"
    # Historical Ganak printed-resolution limitation must have independent
    # oracle and numerical evidence; never recast as true equivalence.
    assert name in GANAK_PRECISION_LIMIT_CASES and solver == "ganak", name
    witness = oracle["cases"][GANAK_PRECISION_LIMIT_CASES[name]]
    assert witness["numerically_consistent_up_to_global_phase"] is True
    assert oracle["certified_epsilon_distance"] is False
    assert 0 <= witness["phase_corrected_frobenius_normalized"] < 1e-10
    assert row["verdict"] == row["wmc_numerical_verdict"] == "not_equivalent"
    assert row["wmc_printed_verdict"] == "unknown"
    assert row["wmc_precision_reason"] == "ganak_point_estimate_resolution_limited"
    width = row["wmc_print_resolution_distance"]
    assert isinstance(width, (int, float)) and math.isfinite(width) and width > 1e-8
    return "EXTERNAL_GANAK_PRINT_LIMITATION"


def prepare(sha, output):
    from scripts.check_codspeed_source_oracle import evaluate
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() == sha
    oracle = evaluate(ROOT, sha)
    rows = {}
    for case in ALL_WALLTIME_CASES:
        name, filename, strategy, solver, reverse, backend, *methods = case
        method = methods[0] if methods else "hybrid"
        negative = name in QASM261_WALLTIME_CASE_IDS
        variant, corpus = ("random_rotation", "qiskit-2.6.1-opt0") if negative else ("transpiled", "historical")
        folder = ROOT / "benchmarks/MQTBench"
        left = folder / filename
        right = (folder / corpus / "Random_Rotation" / filename if negative
                 else folder / "h,ry,rz,cx" / filename)
        if reverse:
            left, right = right, left
        env = dict(os.environ, QUPRS_DIAGNOSTIC_RR_TOLERANCE="1e-10",
                   QUPRS_DIAGNOSTIC_DISTANCE_TOLERANCE="1e-8",
                   QUPRS_DIAGNOSTIC_PHASE_TOLERANCE="1e-8",
                   QUPRS_DIAGNOSTIC_GPMC_DIGITS="90" if negative else "30",
                   QUPRS_CROSS_METHOD_SOLVER_TIMEOUT="90")
        proc = subprocess.run(
            [sys.executable, str(ROOT/"benchmarks/codspeed/solver_case.py"), str(ROOT),
             filename, strategy, solver, backend, str(int(reverse)), variant, method, corpus],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=110, check=True,
        )
        markers = [json.loads(line[len(PREFIX):]) for line in proc.stdout.splitlines()
                   if line.startswith(PREFIX)]
        assert len(markers) == 1, name
        row = markers[0]
        status = qualify(row, case, oracle)
        if status == "EXTERNAL_GANAK_PRINT_LIMITATION":
            expected_hashes = oracle["cases"][GANAK_PRECISION_LIMIT_CASES[name]]["qasm_sha256"]
            assert sorted(expected_hashes) == sorted([digest(left), digest(right)])
        rows[name] = dict(row, status=status, backend=backend, strategy=strategy,
                          reverse=reverse, source_sha256=[digest(left), digest(right)])
        print("WALLTIME_HANDOFF", name, status, row["verdict"], flush=True)
    assert rows.keys() == ALL_WALLTIME_CASE_IDS
    output.write_text(json.dumps({"sha":sha, "status":"HEAD_SEMANTIC_HANDOFF_PASS",
                                  "cases":rows, "source_oracle":oracle}, indent=2)+"\n")


def one(folder, pattern):
    found = list(folder.glob(pattern))
    assert len(found) == 1, (pattern, found)
    return json.loads(found[0].read_text())


def audit(sha, artifacts, walltime_base_sha="", output=None, summary=None, *, solver_only_requested=False):
    handoff = one(artifacts, "quprs-sha-walltime-handoff/**/walltime-handoff.json")
    assert handoff["sha"] == sha and handoff["status"] == "HEAD_SEMANTIC_HANDOFF_PASS"
    assert handoff["cases"].keys() == ALL_WALLTIME_CASE_IDS
    native = one(artifacts, "quprs-sha-rawmocs-cpu-rust/**/evidence.json")
    assert native["sha"] == sha and native["status"] == "NATIVE_SIMULATION_OUTPUT_PARITY_PASS"
    controls = native.get("ganak_timed_controls", [])
    assert controls in ([], ["hh1_eq", "t1_neq"])
    extra = native.get("fairness_api_extra_cases", [])
    assert extra in ([], ["grover2"])
    if extra:
        assert controls == ["hh1_eq", "t1_neq"]
        assert native["cases"]["grover2"]["method"] == "wmc_only"
        assert native["cases"]["grover2"]["verdicts"] == {"gpmc": "equivalent", "rawmocs": "equivalent"}
    assert native["solver_only_measured"] is solver_only_requested
    assert not (solver_only_requested and (controls or extra))
    e2e_count = (12 if solver_only_requested else 8) + len(controls) + 2 * len(extra)
    solver_only_count = 10 if solver_only_requested else 0
    assert native["e2e_output_count"] == e2e_count
    assert native["solver_only_output_count"] == solver_only_count
    assert native["completed_output_count"] == e2e_count + solver_only_count
    for case in controls:
        row = native["cases"][case]
        assert row["ganak_e2e_scope"] == "TIMED_CONTROL_PILOT"
        expected = "equivalent" if case == "hh1_eq" else "not_equivalent"
        assert all(row["verdicts"][s] == expected for s in ("gpmc", "ganak", "rawmocs"))
        assert row["ganak_resolution"] == "PASS"
    assert native["simulation_track_subprocess"] is True
    assert native["ganak_version"] == "2.8.0"
    assert native["ganak_printed_count_contract"] == "componentwise_print_interval_overlap_v1"
    assert native["ganak_e2e_measurement"] == "UNTIMED_SEMANTIC_ONLY"
    for case in ("vqe4", "grover4"):
        measured = native["cases"][case]
        semantic = handoff["cases"][f"{case}_ganak"]
        assert measured["source_sha256"] == semantic["source_sha256"]
        assert measured["verdicts"]["ganak"] == semantic["verdict"]
        assert measured["ganak_resolution"] == semantic["status"]
        assert measured["ganak_e2e_scope"] == "UNTIMED_SEMANTIC_ONLY"
        assert len(measured["ganak_e2e_witness_sha256"]) == 64
        assert measured["ganak_weight_records"] > 0 and len(measured["ganak_cnf_sha256"]) == 64
        diagnostic = measured["ganak_print_diagnostic"]
        assert diagnostic["status"] == "PRINT_INTERVAL_OVERLAP"
        assert diagnostic["component_overlap"] == [True, True]
        assert diagnostic["arithmetic_certified"] is False
        assert diagnostic["matched_working_precision"] is False
    # Fail closed when manual WallTime is requested but its report is missing.
    # On recurring CI, do not silently admit a WallTime report at all.
    reports = list(artifacts.glob("walltime-report/**/paired-walltime-report.json"))
    assert len(reports) == int(bool(walltime_base_sha)), ("WallTime request/report mismatch", reports)
    if walltime_base_sha:
        wall = json.loads(reports[0].read_text())
        assert wall["head_sha"] == sha and wall["base_sha"] == walltime_base_sha and not wall["errors"]
        paired = {r["case"]:r for r in wall["cases"]}
        assert paired.keys() == ALL_WALLTIME_CASE_IDS
        for name, row in handoff["cases"].items():
            assert row["verdict"] == paired[name]["verdict_head"], name
            assert paired[name]["solver_invoked_head"] is True, name
        print("WALLTIME_HEAD_OVERLAP_PASS", len(paired))
    receipt = {
        "schema": "quprs-simulation-first-v1",
        "sha": sha,
        "status": "NATIVE_SIMULATION_AND_HEAD_HANDOFF_PASS",
        "native_simulation_completed_output_count": native["completed_output_count"],
        "native_e2e_output_count": e2e_count,
        "native_solver_only_output_count": solver_only_count,
        "ganak_e2e_measurement": native["ganak_e2e_measurement"],
        "ganak_timed_controls": controls,
        "semantic_case_count": len(handoff["cases"]),
        "walltime": "MANUAL_HEAD_PARITY_PASS" if walltime_base_sha else "NOT_REQUESTED",
        "walltime_base_sha": walltime_base_sha or None,
        "semantic_statuses": {name: row["status"] for name, row in handoff["cases"].items()},
        "performance_certified": False,
    }
    if output:
        output.write_text(json.dumps(receipt, indent=2)+"\n")
    if summary:
        with summary.open("a") as stream:
            stream.write(
                "## Simulation-first exact-HEAD admission\n\n"
                f"- HEAD: {sha}\n"
                f"- Native Simulation output parity: {native['completed_output_count']}\n"
                f"- HEAD semantic handoff: {len(handoff['cases'])}/10\n"
                f"- Paired WallTime: {receipt['walltime']}\n"
                "- CPU Simulation is not elapsed-time certification.\n\n"
            )
    print("NATIVE_SIMULATION_AND_HEAD_HANDOFF_PASS", len(handoff["cases"]), receipt["walltime"])
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["prepare", "audit"])
    p.add_argument("--sha", required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--artifacts", type=Path)
    p.add_argument("--walltime-base-sha", default="")
    p.add_argument("--summary", type=Path)
    p.add_argument("--solver-only-requested", action="store_true")
    a = p.parse_args()
    if a.stage == "prepare":
        prepare(a.sha, a.output)
    else:
        audit(a.sha, a.artifacts, a.walltime_base_sha, a.output, a.summary,
              solver_only_requested=a.solver_only_requested)
