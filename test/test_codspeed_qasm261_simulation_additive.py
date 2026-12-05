"""Frozen legacy and additive QASM261 Simulation source identity guards."""
import hashlib
import json
from pathlib import Path

from benchmarks.codspeed.simulation_addon import (
    BACKENDS, CORPUS_VERSION, LEGACY_EQ_CASE_IDS, OPTIMIZED_EQ_CASE_IDS, OPTIMIZED_CORPUS, QASM261_CASES, QASM261_COUNT,
    QASM261_SHA256, QASM261_URIS, SOLVERS,
)
ROOT = Path(__file__).resolve().parents[1]


def test_additive_primary_solver_matrix_preserves_base_count():
    assert {case[0] for case in QASM261_CASES} == {
        "qnn4_legacy_eq", "qwalk4_opt2_eq", "qpeinexact8_opt2_eq", "wstate8_legacy_eq",
    }
    assert len(QASM261_URIS) == len(set(QASM261_URIS)) == QASM261_COUNT == 16
    assert hashlib.sha256(
        "\n".join(sorted(QASM261_URIS)).encode("utf-8")
    ).hexdigest() == QASM261_SHA256
    assert {u.split("::")[0] for u in QASM261_URIS} == {
        "benchmarks/codspeed/test_mqt_qasm261_simulation.py"
    }
    assert len(BACKENDS) == 2 and SOLVERS == ("gpmc", "rawmocs")
    # Before v0.14 release, the Ganak aliases were dev-only and retired:
    # Historical host-only additive cohort excluded child Solver CPU; preserve its identity.
    assert all("_ganak_" not in uri for uri in QASM261_URIS)
    assert all(sum(f"_{solver}_" in uri for uri in QASM261_URIS) == 8 for solver in SOLVERS)


def test_all_four_additive_pairs_match_pinned_source():
    manifest = json.loads((
        ROOT / "benchmarks/MQTBench" / CORPUS_VERSION / "manifest.json"
    ).read_text(encoding="utf-8"))
    index = {row["file"]: row for row in manifest["files"]}
    optimized_root = ROOT / "benchmarks/MQTBench" / OPTIMIZED_CORPUS
    optimized = json.loads((optimized_root / "manifest.json").read_text())
    assert optimized["qiskit_version"] == "2.6.3"
    assert optimized["optimization_level"] == 2
    assert optimized["basis_gates"] == ["u3", "cx"]
    assert optimized["seed_transpiler"] == 42
    optimized_index = {row["file"]: row for row in optimized["files"]}
    # Existing legacy-transpiled targets, independently verified up to global phase.
    legacy_eq_hashes = {
        "qnn4_legacy_eq": "4d83b6a6aaed9ff67afadb391568410cc381ca1251a423720bb547d48add5f27",
        "wstate8_legacy_eq": "673769a5b211534250f4fe3c7dcd7a9e67f0ce5fd74104e2998eb41ad4216e4c",
    }
    assert set(legacy_eq_hashes) == LEGACY_EQ_CASE_IDS
    for case_id, filename, strategy, reverse in QASM261_CASES:
        row = index[filename]
        original = ROOT / "benchmarks/MQTBench" / filename
        assert (ROOT / row["source_path"]) == original
        assert hashlib.sha256(original.read_bytes()).hexdigest() == row["source_sha256"]
        if case_id in LEGACY_EQ_CASE_IDS:
            legacy_target = ROOT / "benchmarks/MQTBench/h,ry,rz,cx" / filename
            assert hashlib.sha256(legacy_target.read_bytes()).hexdigest() == legacy_eq_hashes[case_id]
            continue
        assert case_id in OPTIMIZED_EQ_CASE_IDS
        entry = optimized_index[filename]
        target = optimized_root / "u3,cx" / filename
        assert hashlib.sha256(original.read_bytes()).hexdigest() == entry["source_sha256"]
        assert hashlib.sha256(target.read_bytes()).hexdigest() == entry["target_sha256"]
        assert entry["expected_binary"] == "EQ"
        assert 0 <= entry["phase_aligned_normalized_frobenius"] < 1e-10
        # Independent source-unitary check outside the measured verifier.
        import numpy as np
        from qiskit import qasm2
        from qiskit.quantum_info import Operator
        left = Operator(qasm2.load(str(original))).data
        right = Operator(qasm2.load(str(target))).data
        phase = np.vdot(left, right)
        assert abs(phase) > 0
        phase /= abs(phase)
        assert np.linalg.norm(right - phase * left) / np.sqrt(len(left)) < 1e-10



def test_additive_does_not_change_legacy_case_selection():
    import importlib.util
    module_path = ROOT / "test/_benchmark_cases.py"
    spec = importlib.util.spec_from_file_location("legacy_cases_exact", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert 2 * len(module.FEYNMAN_CASES) + 4 * len(module.MQT_CASES) == 32
