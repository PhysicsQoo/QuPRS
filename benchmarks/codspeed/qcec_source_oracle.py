"""Independent large-source sanity using the pinned QCEC alternating checker.

Floating-point source sanity only; never a rigorous projective-distance bound.
"""
from importlib.metadata import version

QCEC_VERSION = "3.12.0"
CORE_VERSION = "3.12.0"
DEADLINE = 20
CONFIG = dict(method="alternating", parallel=False, nthreads=1,
              run_simulation_checker=False, run_zx_checker=False,
              check_partial_equivalence=False, check_approximate_equivalence=False,
              transform_dynamic_circuit=False, trace_threshold=1e-10,
              numerical_tolerance=1e-12)
POSITIVE = {"equivalent", "equivalent_up_to_global_phase"}


def classify(result):
    if not isinstance(result, dict):
        raise ValueError("invalid QCEC result")
    verdict = result.get("equivalence")
    checkers = result.get("checkers")
    if verdict in POSITIVE and isinstance(checkers, list) and checkers and all(
            isinstance(c, dict) and c.get("checker") == "decision_diagram_alternating"
            for c in checkers):
        return "QCEC_SOURCE_SANITY_PASS"
    if verdict == "not_equivalent":
        return "SOURCE_SANITY_FAIL"
    return "INDEPENDENT_ORACLE_REQUIRED"


def validate_evidence(row, hashes):
    widths = row.get("qubits")
    if (row.get("source_sha256") != hashes
            or row.get("qcec_version") != QCEC_VERSION
            or row.get("mqt_core_version") != CORE_VERSION
            or row.get("qcec_configuration") != CONFIG
            or row.get("deadline_seconds") != DEADLINE
            or row.get("full_unitary_gate_only") is not True
            or row.get("certified_epsilon_distance") is not False
            or not isinstance(widths, list) or len(widths) != 2
            or not all(type(w) is int and w > 8 for w in widths)
            or widths[0] != widths[1]
            or classify(row.get("qcec_result")) != "QCEC_SOURCE_SANITY_PASS"):
        raise ValueError("invalid independent QCEC source evidence")


def evaluate(circuits, base):
    from qiskit.circuit import Gate
    if any(c.num_clbits or c.num_parameters or any(
            not isinstance(inst.operation, Gate) and inst.operation.name != "barrier"
            for inst in c.data) for c in circuits):
        return dict(base, status="UNSUPPORTED_SOURCE_SEMANTICS")
    try:
        installed = version("mqt-qcec")
        core = version("mqt-core")
    except Exception:
        return dict(base, status="INDEPENDENT_ORACLE_REQUIRED")
    if installed != QCEC_VERSION or core != CORE_VERSION:
        return dict(base, status="INDEPENDENT_ORACLE_VERSION_MISMATCH")
    from mqt.qcec import verify_with_hard_timeout
    details = dict(base, qcec_version=installed, mqt_core_version=core,
                   qcec_configuration=CONFIG.copy(), deadline_seconds=DEADLINE,
                   full_unitary_gate_only=True)
    try:
        result = verify_with_hard_timeout(*circuits, deadline=DEADLINE, **CONFIG)
    except TimeoutError:
        return dict(details, status="INDEPENDENT_ORACLE_TIMEOUT")
    return dict(details, status=classify(result), qcec_result=result)
