"""Exact-head admission of the bounded three-solver pilot, not performance certification."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

CASES = {"t1_neq": "not_equivalent", "hh1_eq": "equivalent",
         "vqe4": "positive", "grover2": "equivalent"}
SOLVERS = ("gpmc", "ganak", "rawmocs")
CONTROLS = ["hh1_eq", "t1_neq"]
PAIRS = {(case, solver) for case in CASES for solver in SOLVERS
         if solver != "ganak" or case in CONTROLS}


def one(folder, pattern):
    matches = list(folder.glob(pattern))
    assert len(matches) == 1, (pattern, matches)
    return matches[0]


def verify_api(folder, sha, backend):
    manifest = json.loads(one(folder, "**/manifest.json").read_text())
    raw = one(folder, "**/solver-cpu.json")
    assert manifest["sha"] == sha and manifest["fixture_revision_sha"] == sha
    assert manifest["family"] == "solver-cpu" and manifest["instrument"] == "simulation"
    assert manifest["measurement_status"] == "uploaded_by_codspeed_action"
    assert manifest["measurement_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    measurements = json.loads(raw.read_text())["benchmarks"]
    prefix = "benchmarks/codspeed/test_rawmocs_matrix.py::test_rawmocs_solver_inclusive_matrix"
    expected_uris = {f"{prefix}[{c}-{s}-{backend}-" +
                     ("fair-v3-wheel]" if backend == "python" and s == "rawmocs" else "fair-v2]")
                     for c, s in PAIRS}
    wheel_sha = None
    if backend == "python":
        pin = json.loads((Path(__file__).resolve().parent / "web/rawmocs-release.json").read_text())
        name = f"rawmocs-{pin['version']}-cp312-cp312-manylinux_2_28_x86_64.whl"
        receipt = json.loads(one(folder, "**/rawmocs-wheel-receipt.json").read_text())
        wheel_sha = pin["assets"][name]["sha256"]
        assert receipt["sha"] == sha and receipt["version"] == pin["version"] and receipt["revision"] == pin["revision"]
        assert receipt["name"] == name and receipt["wheel_sha256"] == wheel_sha
        assert receipt["distribution"] == "official-wheel"
        assert len(receipt["native_sha256"]) == 64 and all(c in "0123456789abcdef" for c in receipt["native_sha256"])
    assert len(measurements) == len(expected_uris)
    assert {r["uri"] for r in measurements} == expected_uris
    rows = [json.loads(x) for x in one(folder, "**/rawmocs-matrix.jsonl").read_text().splitlines()]
    index = {(r["case_id"], r["solver"]): r for r in rows}
    expected = PAIRS
    assert len(rows) == len(expected) and index.keys() == expected
    for (case, solver), row in index.items():
        assert row["backend"] == backend and row["fairness_pilot"] is True
        assert row["rawmocs_wheel_sha256"] == (wheel_sha if solver == "rawmocs" else None)
        assert row["solver_invoked"] is True and row["timeout_seconds"] == 30
        assert row["scope"] == "solver_inclusive_end_to_end_simulation"
        assert row["requested_gpmc_digits"] == 30
        assert row["requested_rr_tolerance"] == 1e-10
        assert row["requested_distance_tolerance"] == row["requested_phase_tolerance"] == 1e-8
        assert row["method"] == ("hybrid" if CASES[case] == "positive" else "wmc_only")
        for key in ("source_sha256", "strategy", "reverse", "rawmocs_version", "rawmocs_revision"):
            assert row[key] == index[(case, "gpmc")][key]
        assert len(row["source_sha256"]) == 2 and all(
            len(h) == 64 and all(c in "0123456789abcdef" for c in h) for h in row["source_sha256"])
        wanted = {"equivalent", "equivalent*"} if CASES[case] == "positive" else {CASES[case]}
        assert row["classification"] == "EXPECTED_VERDICT" and row["verdict"] in wanted
    return index, manifest


def audit(folder, sha):
    python, py_manifest = verify_api(folder / "quprs-sha-rawmocs-cpu-python-fair", sha, "python")
    rust, rust_manifest = verify_api(folder / "quprs-sha-rawmocs-cpu-rust-api", sha, "rust")
    native = json.loads(one(folder / "quprs-sha-rawmocs-cpu-rust", "**/evidence.json").read_text())
    assert native["sha"] == sha and native["status"] == "NATIVE_SIMULATION_OUTPUT_PARITY_PASS"
    assert native["simulation_track_subprocess"] is True
    assert native["ganak_timed_controls"] == CONTROLS and native["completed_output_count"] == 18
    assert native["fairness_api_extra_cases"] == ["grover2"]
    assert native["ganak_e2e_measurement"] == "UNTIMED_SEMANTIC_ONLY"
    for case in CASES:
        for solver in (s for s in SOLVERS if (case, s) in PAIRS):
            p, r = python[(case, solver)], rust[(case, solver)]
            for key in ("source_sha256", "method", "strategy", "reverse", "rawmocs_version", "rawmocs_revision"):
                assert p[key] == r[key], (case, solver, key)
            n = native["cases"][case]
            assert p["source_sha256"] == n["source_sha256"] and p["method"] == n["method"]
            assert p["strategy"] == n["strategy"]
            assert p["rawmocs_version"] == native["rawmocs_version"]
            assert p["rawmocs_revision"] == native["rawmocs_revision"]
        if case in CONTROLS:
            n = native["cases"][case]
            assert n["ganak_e2e_scope"] == "TIMED_CONTROL_PILOT"
            assert n["ganak_resolution"] == "PASS"
            assert all(n["verdicts"][s] == CASES[case] for s in SOLVERS)
        elif case == "vqe4":
            assert native["cases"][case]["ganak_e2e_scope"] == "UNTIMED_SEMANTIC_ONLY"
        else:
            assert "ganak" not in native["cases"][case]["verdicts"]
            assert "ganak_e2e_scope" not in native["cases"][case]
    return {"sha": sha, "status": "BOUNDED_FAIRNESS_PILOT_EVIDENCE_COMPLETE",
            "api_case_count": len(python) + len(rust),
            "native_ganak_timed_controls": CONTROLS,
            "native_ganak_hybrid_e2e": "NOT_SCHEDULED_REFERENCE_SCOPE",
            "api_ganak_hybrid_e2e": "NOT_SCHEDULED_REFERENCE_SCOPE",
            "api_runner_cohorts": [py_manifest.get("cpu_model"), rust_manifest.get("cpu_model")],
            "performance_certified": False,
            "matched_working_precision": False}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--sha", required=True)
    p.add_argument("--artifacts", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    result = audit(a.artifacts, a.sha)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"])
