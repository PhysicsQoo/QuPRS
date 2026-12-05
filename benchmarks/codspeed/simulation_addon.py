"""Four distinct Hybrid circuit families, paired across primary solvers and backends."""
from __future__ import annotations

CORPUS_VERSION = "qiskit-2.6.1-opt0"
CORPUS_BASE = "benchmarks/MQTBench"
QASM261_CASES = (
    ("qnn4_legacy_eq", "qnn_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("qwalk3_negative", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_3.qasm", "proportional", False),
    ("qpeinexact8_negative", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
    ("wstate8_legacy_eq", "wstate_nativegates_ibm_qiskit_opt0_8.qasm", "proportional", False),
)
SOLVERS = ("gpmc", "rawmocs")
BACKENDS = ("python", "rust")
QASM261_SUITE_ID = "mqtbench-mixed-v6-cpu"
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
V3_NEGATIVE_URIS = frozenset(
    f"{QASM261_NODE_PREFIX}[q261_{case_id}_{solver}_{backend}]"
    for case_id in (*NEGATIVE_CASE_IDS, "qnn4_negative", "wstate4_negative")
    for solver in ("gpmc",) for backend in BACKENDS
)
QASM261_COUNT = 16
QASM261_SHA256 = "37d20c155e4abb3e58c0991a7f3ba393b2355ac717092e79178530a764288093"
