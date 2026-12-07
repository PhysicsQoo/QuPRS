"""Frozen legacy and additive QASM261 Simulation source identity guards."""
import hashlib
import json
from pathlib import Path

from benchmarks.codspeed.simulation_addon import (
    BACKENDS, CORPUS_VERSION, EQ_CASES, LEGACY_EQ_CASE_IDS, NEGATIVE_CASES, OPTIMIZED_EQ_CASE_IDS,
    OPTIMIZED_CORPUS, QASM261_CASES, QASM261_COUNT,
    QASM261_SHA256, QASM261_URIS, SOLVERS,
)
ROOT = Path(__file__).resolve().parents[1]


def test_additive_primary_solver_matrix_preserves_base_count():
    assert {case[0] for case in QASM261_CASES} == {
        "qnn4_legacy_eq", "qwalk4_opt2_eq", "qpeinexact8_opt2_eq", "wstate8_legacy_eq",
        "qwalk3_negative", "qpeinexact8_negative",
    }
    assert len(QASM261_URIS) == len(set(QASM261_URIS)) == QASM261_COUNT == 24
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
    assert all(sum(f"_{solver}_" in uri for uri in QASM261_URIS) == 12 for solver in SOLVERS)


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
    for case_id, filename, strategy, reverse in EQ_CASES:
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



def test_negative_pairs_preserve_source_and_perturbation():
    root = ROOT / "benchmarks/MQTBench"
    manifest = json.loads((root / CORPUS_VERSION / "manifest.json").read_text())
    source_hashes = {row["file"]: row["source_sha256"] for row in manifest["files"]}
    target_hashes = {
        "qwalk3_negative": "e12d5e603827136e44b10c05834afbefe49320636fd3278a673cfa6fbd4cc019",
        "qpeinexact8_negative": "7f48d77c1693c7227e460b3c0a509dbedd4292fcc7571c6bb4a4a97f8d5891b0",
    }
    assert {case[0] for case in NEGATIVE_CASES} == set(target_hashes)
    for case, name, strategy, reverse in NEGATIVE_CASES:
        assert strategy == "proportional" and reverse is False
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == source_hashes[name]
        target = root / CORPUS_VERSION / "Random_Rotation" / name
        assert hashlib.sha256(target.read_bytes()).hexdigest() == target_hashes[case]


def test_additive_does_not_change_legacy_case_selection():
    import importlib.util
    module_path = ROOT / "test/_benchmark_cases.py"
    spec = importlib.util.spec_from_file_location("legacy_cases_exact", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert 2 * len(module.FEYNMAN_CASES) + 4 * len(module.MQT_CASES) == 32
