"""12 source-pinned QASM261 Hybrid CPU cases; preserve original legacy 32.

Historical host-only v0.14 suite retired the 12 additive Ganak aliases.
The original additive inventory is retained in the versioned suite catalog.
The active inventory replaces redundant family coverage without increasing count.
The new solver-inclusive suite uses separately versioned measurement URIs.
"""
from __future__ import annotations

CORPUS_VERSION = "qiskit-2.6.1-opt0"
CORPUS_BASE = "benchmarks/MQTBench"
QASM261_CASES = (
    ("qnn4_negative", "qnn_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qwalk3_negative", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_3.qasm", "proportional", False),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True),
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False),
    ("qpeinexact8_negative", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
    ("wstate4_negative", "wstate_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
)
SOLVERS = ("gpmc",)  # Preserve the pinned additive cohort; not a solver comparison.
BACKENDS = ("python", "rust")
QASM261_SUITE_ID = "qiskit-2.6.1-opt0-v4-cpu"
QASM261_NODE_PREFIX = "benchmarks/codspeed/test_mqt_qasm261_simulation.py::test_versioned_mqt_simulation"
QASM261_URIS = tuple(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id, _, _, _ in QASM261_CASES
    for solver in SOLVERS
    for backend in BACKENDS
)
# Explicit changed targets: these short, source-pinned faults must reach WMC.
NEGATIVE_CASE_IDS = frozenset({"qnn4_negative", "qwalk3_negative", "qpeinexact8_negative", "wstate4_negative"})
NEGATIVE_URIS = frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in NEGATIVE_CASE_IDS for solver in SOLVERS for backend in BACKENDS
)
QASM261_COUNT = 12
QASM261_SHA256 = "cce54ba7e20b3fa1afd57353a651f7a2e119295de0a7cc7119423cdc050b0031"
