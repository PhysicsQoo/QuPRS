"""Exact-head admission of the bounded three-solver pilot, not performance certification."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.reference_outcomes import validate_row
from benchmarks.codspeed.native_measurement_scope import validate_inventory

CASES = {"t1_neq": "not_equivalent", "hh1_eq": "equivalent",
         "vqe4": "positive", "grover4": "positive"}
SOLVERS = ("gpmc", "ganak", "rawmocs")
CONTROLS = ["hh1_eq", "t1_neq"]


def solvers_for(case):
    return SOLVERS if case in CONTROLS else ("gpmc", "rawmocs")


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
    expected_uris = {f"{prefix}[{c}-{s}-{backend}-fair-v3]" for c in CASES for s in solvers_for(c)}
    assert len(measurements) == len(expected_uris)
    assert {r["uri"] for r in measurements} == expected_uris
    rows = [json.loads(x) for x in one(folder, "**/rawmocs-matrix.jsonl").read_text().splitlines()]
    index = {(r["case_id"], r["solver"]): r for r in rows}
    expected = {(c, s) for c in CASES for s in solvers_for(c)}
    assert len(rows) == len(expected) and index.keys() == expected
    for (case, solver), row in index.items():
        assert row["backend"] == backend and row["fairness_pilot"] is True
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
        validate_row(row, CASES[case], reference_scope=True)
    return index, manifest


def audit(folder, sha):
    python, py_manifest = verify_api(folder / "quprs-sha-rawmocs-cpu-python-fair", sha, "python")
    rust, rust_manifest = verify_api(folder / "quprs-sha-rawmocs-cpu-rust-api", sha, "rust")
    native = json.loads(one(folder / "quprs-sha-rawmocs-cpu-rust", "**/evidence.json").read_text())
    assert native["sha"] == sha and native["status"] == "NATIVE_SIMULATION_OUTPUT_PARITY_PASS"
    assert native["simulation_track_subprocess"] is True
    validate_inventory(native, extended=False, fairness=True)
    assert native["ganak_timed_controls"] == CONTROLS
    for case in CASES:
        for solver in solvers_for(case):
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
            assert n["ganak_e2e_scope"] == "TIMED_CONTROL_REFERENCE_V3"
            reference = n["ganak_reference_measured"]
            assert reference["case_id"] == case and reference["solver"] == "ganak"
            assert n["verdicts"]["ganak"] == reference["verdict"]
            assert all(n["verdicts"][s] == CASES[case] for s in ("gpmc", "rawmocs"))
            validate_row(reference, CASES[case], reference_scope=True)
        else:
            assert "ganak" not in native["cases"][case]["verdicts"]
    # The raw export is retained, never treated as a comparable measurement
    # for a censored reference. This receipt is the comparison allowlist.
    api_rows = [row for index in (python, rust) for row in index.values()]
    comparable = [dict(case_id=r["case_id"], solver=r["solver"], backend=r["backend"])
                  for r in api_rows if r["performance_comparable"]]
    censored = [dict(case_id=r["case_id"], solver=r["solver"], backend=r["backend"],
                     verdict=r["verdict"], classification=r["classification"])
                for r in api_rows if not r["performance_comparable"]]
    return {"sha": sha, "status": "BOUNDED_FAIRNESS_PILOT_EVIDENCE_COMPLETE",
            "api_comparable": comparable, "api_censored_references": censored,
            "api_comparable_count": len(comparable),
            "api_censored_reference_count": len(censored),
            "api_case_count": len(python) + len(rust),
            "native_ganak_timed_controls": CONTROLS,
            "native_comparable_references": [c for c in CONTROLS if native["cases"][c]["ganak_reference_measured"]["performance_comparable"]],
            "native_censored_references": [native["cases"][c]["ganak_reference_measured"] for c in CONTROLS
                                           if not native["cases"][c]["ganak_reference_measured"]["performance_comparable"]],
            "native_ganak_hybrid_e2e": "EXCLUDED_REFERENCE_SCOPE",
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
