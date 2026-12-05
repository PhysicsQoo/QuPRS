"""12 source-pinned MQTBench Hybrid CPU cases; preserve original legacy 32.

Historical host-only v0.14 suite retired the 12 additive Ganak aliases.
The original additive inventory is retained in the versioned suite catalog.
The active inventory replaces redundant family coverage without increasing count.
The new solver-inclusive suite uses separately versioned measurement URIs.
"""
from __future__ import annotations

CORPUS_VERSION = "qiskit-2.6.1-opt0"
CORPUS_BASE = "benchmarks/MQTBench"
QASM261_CASES = (
    ("qnn4_legacy_eq", "qnn_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qwalk3_negative", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_3.qasm", "proportional", False),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True),
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False),
    ("qpeinexact8_negative", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
    ("wstate8_legacy_eq", "wstate_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
)
SOLVERS = ("gpmc",)  # Preserve the pinned additive cohort; not a solver comparison.
BACKENDS = ("python", "rust")
QASM261_SUITE_ID = "mqtbench-mixed-v5-cpu"
QASM261_NODE_PREFIX = "benchmarks/codspeed/test_mqt_qasm261_simulation.py::test_versioned_mqt_simulation"
QASM261_URIS = tuple(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id, _, _, _ in QASM261_CASES
    for solver in SOLVERS
    for backend in BACKENDS
)
# Explicit changed targets: these short, source-pinned faults must reach WMC.
NEGATIVE_CASE_IDS = frozenset({"qwalk3_negative", "qpeinexact8_negative"})
# Both legacy EQ pairs have independently checked unitary equivalence.
LEGACY_EQ_CASE_IDS = frozenset({"qnn4_legacy_eq", "wstate8_legacy_eq"})
NEGATIVE_URIS = frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in NEGATIVE_CASE_IDS for solver in SOLVERS for backend in BACKENDS
)
LEGACY_EQ_URIS = frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in LEGACY_EQ_CASE_IDS for solver in SOLVERS for backend in BACKENDS
)
# v3 historical receipts contain two additional negative pairs.
V3_NEGATIVE_URIS = NEGATIVE_URIS | frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in ("qnn4_negative", "wstate4_negative")
    for solver in SOLVERS for backend in BACKENDS
)
QASM261_COUNT = 12
QASM261_SHA256 = "c7c0c74164a196f98694e9679773a53d8d750351ee566c1f4106560e912e9899"
