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
    ("qnn4", "qnn_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qwalk3", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_3.qasm", "proportional", False),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True),
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False),
    ("qpeinexact8", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
    ("wstate4", "wstate_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
)
SOLVERS = ("gpmc",)  # Preserve the pinned additive cohort; not a solver comparison.
BACKENDS = ("python", "rust")
QASM261_SUITE_ID = "qiskit-2.6.1-opt0-v3-cpu"
QASM261_NODE_PREFIX = "benchmarks/codspeed/test_mqt_qasm261_simulation.py::test_versioned_mqt_simulation"
QASM261_URIS = tuple(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id, _, _, _ in QASM261_CASES
    for solver in SOLVERS
    for backend in BACKENDS
)
QASM261_COUNT = 12
QASM261_SHA256 = "43fbc5cbec40cf83bb62a799f78e69eb29de37fe86cb46c4574e80f680447276"
