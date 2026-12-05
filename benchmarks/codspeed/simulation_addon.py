"""Four distinct Hybrid circuit families, paired across primary solvers and backends."""
from __future__ import annotations

CORPUS_VERSION = "qiskit-2.6.1-opt0"
CORPUS_BASE = "benchmarks/MQTBench"
QASM261_CASES = (
    ("qnn4_legacy_eq", "qnn_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qwalk4_opt2_eq", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qpeinexact8_opt2_eq", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
    ("wstate8_legacy_eq", "wstate_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
)
SOLVERS = ("gpmc", "rawmocs")
BACKENDS = ("python", "rust")
QASM261_SUITE_ID = "mqtbench-eq-v7-cpu"
QASM261_NODE_PREFIX = "benchmarks/codspeed/test_mqt_qasm261_simulation.py::test_versioned_mqt_simulation"
QASM261_URIS = tuple(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id, _, _, _ in QASM261_CASES
    for solver in SOLVERS
    for backend in BACKENDS
)
# Historical NEQ receipts preserved for v3–v5.
NEGATIVE_CASE_IDS = frozenset({"qwalk3_negative", "qpeinexact8_negative"})
# All active EQ pairs have independently checked unitary equivalence.
OPTIMIZED_CORPUS = "qiskit-2.6.3-opt2"
OPTIMIZED_EQ_CASE_IDS = frozenset({"qwalk4_opt2_eq", "qpeinexact8_opt2_eq"})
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
V3_NEGATIVE_URIS = frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in (*NEGATIVE_CASE_IDS, "qnn4_negative", "wstate4_negative")
    for solver in ("gpmc",) for backend in BACKENDS
)
EQ_CASE_IDS = LEGACY_EQ_CASE_IDS | OPTIMIZED_EQ_CASE_IDS
EQ_URIS = frozenset(QASM261_URIS)
QASM261_COUNT = 16
QASM261_SHA256 = "771110d67d5695dae96e7adf7bcc6ef0f76de194bd32579617751fd1d13a4205"
