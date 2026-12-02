"""Offline fail-closed receipt tests; never execute solvers or measure performance."""
import json
from pathlib import Path

import pytest

from benchmarks.codspeed.case_registry import ALL_WALLTIME_CASE_IDS
from scripts.check_codspeed_walltime_handoff import audit


SHA = "a" * 40
BASE = "b" * 40


def put(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


@pytest.fixture
def receipts(tmp_path):
    handoff = put(tmp_path, "quprs-sha-walltime-handoff/walltime-handoff.json", {
        "sha": SHA, "status": "HEAD_SEMANTIC_HANDOFF_PASS",
         "cases": {name: {"verdict": "equivalent", "status": "PASS",
                          "source_sha256": ["a"*64, "b"*64]}
                  for name in ALL_WALLTIME_CASE_IDS},
    })
    native = put(tmp_path, "quprs-sha-rawmocs-cpu-rust/evidence.json", {
        "sha": SHA, "status": "NATIVE_SIMULATION_OUTPUT_PARITY_PASS",
        "completed_output_count": 8, "simulation_track_subprocess": True,
        "solver_only_measured": False, "e2e_output_count": 8, "solver_only_output_count": 0,
        "ganak_version": "2.8.0",
        "ganak_printed_count_contract": "componentwise_print_interval_overlap_v1",
        "ganak_e2e_measurement": "UNTIMED_SEMANTIC_ONLY",
        "cases": {name: {"source_sha256": ["a"*64, "b"*64],
                         "verdicts": {"ganak":"equivalent"},
                         "ganak_resolution": "PASS", "ganak_weight_records": 2,
                         "ganak_e2e_scope": "UNTIMED_SEMANTIC_ONLY",
                         "ganak_e2e_witness_sha256": "d"*64,
                         "ganak_cnf_sha256": "c"*64,
                         "ganak_print_diagnostic": {
                             "status": "PRINT_INTERVAL_OVERLAP",
                             "component_overlap": [True, True],
                             "arithmetic_certified": False,
                             "matched_working_precision": False,
                         }}
                  for name in ("vqe4","grover4")},
    })
    return tmp_path, handoff, native


def walltime(root, base=BASE):
    return put(root, "walltime-report/paired-walltime-report.json", {
        "head_sha": SHA, "base_sha": base, "errors": [],
        "cases": [{"case": name, "verdict_head": "equivalent", "solver_invoked_head": True}
                  for name in ALL_WALLTIME_CASE_IDS],
    })


def test_routine_simulation_only(receipts):
    root, _, _ = receipts
    assert audit(SHA, root)["walltime"] == "NOT_REQUESTED"


def test_explicit_manual_walltime(receipts):
    root, _, _ = receipts
    walltime(root)
    assert audit(SHA, root, BASE)["walltime"] == "MANUAL_HEAD_PARITY_PASS"


def test_missing_manual_report_fails(receipts):
    root, _, _ = receipts
    with pytest.raises(AssertionError):
        audit(SHA, root, BASE)


def test_unrequested_walltime_report_fails(receipts):
    root, _, _ = receipts
    walltime(root)
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_wrong_base_fails(receipts):
    root, _, _ = receipts
    walltime(root, "c" * 40)
    with pytest.raises(AssertionError):
        audit(SHA, root, BASE)


@pytest.mark.parametrize("kind", ["native", "handoff"])
def test_required_receipt_missing_fails(receipts, kind):
    root, handoff, native = receipts
    (native if kind == "native" else handoff).unlink()
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_wrong_head_fails(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value["sha"] = BASE
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_ganak_native_semantic_mismatch_fails(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value["cases"]["vqe4"]["verdicts"]["ganak"] = "not_equivalent"
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_ganak_disjoint_interval_receipt_fails(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value["cases"]["vqe4"]["ganak_print_diagnostic"]["component_overlap"] = [True, False]
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_ganak_untimed_evidence_cannot_be_counted_as_simulation(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value["completed_output_count"] = 14
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)


def test_manual_solver_only_scope_is_explicit(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value.update(solver_only_measured=True, completed_output_count=22,
                 e2e_output_count=12, solver_only_output_count=10)
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)
    receipt = audit(SHA, root, solver_only_requested=True)
    assert receipt["native_e2e_output_count"] == 12
    assert receipt["native_solver_only_output_count"] == 10


def test_missing_requested_solver_only_fails(receipts):
    root, _, _ = receipts
    with pytest.raises(AssertionError):
        audit(SHA, root, solver_only_requested=True)


def test_routine_solver_only_count_rejected(receipts):
    root, _, native = receipts
    value = json.loads(native.read_text())
    value.update(solver_only_output_count=6, completed_output_count=14)
    native.write_text(json.dumps(value))
    with pytest.raises(AssertionError):
        audit(SHA, root)
