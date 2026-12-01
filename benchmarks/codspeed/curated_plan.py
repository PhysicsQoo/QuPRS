"""Revalidate candidate-only qualification receipts before Simulation collection."""
from __future__ import annotations

import math
from benchmarks.codspeed.curated_qualification import OPTIONS, SUITE, qualify
from benchmarks.codspeed.suite_compat import suite_spec_digest


from benchmarks.codspeed.qcec_source_oracle import validate_evidence


def validate_oracle(independent, hashes):
    if independent.get("source_sha256") != hashes:
        raise ValueError("oracle source identity mismatch")
    if independent.get("status") == "NUMERICAL_SOURCE_SANITY_PASS":
        widths = independent.get("qubits")
        residual = independent.get("phase_corrected_frobenius_normalized")
        errors = independent.get("unitarity_residuals")
        if (not isinstance(widths, list) or len(widths) != 2
                or not all(type(w) is int and 1 <= w <= 8 for w in widths)
                or widths[0] != widths[1]
                or independent.get("certified_epsilon_distance") is not False
                or not independent.get("qiskit_version")
                or not isinstance(errors, list) or len(errors) != 2
                or not all(type(x) in (int, float) and math.isfinite(x)
                           and 0 <= x < 1e-10 for x in [residual, *errors])):
            raise ValueError("invalid independent numerical evidence")
    elif independent.get("status") == "QCEC_SOURCE_SANITY_PASS":
        validate_evidence(independent, hashes)


def build_plan(receipt, suite, hashes, *, sha, tree, backend):
    if (receipt.get("schema") != "quprs-curated-e2e-qualification-v1"
            or receipt.get("sha") != sha or receipt.get("tree_sha") != tree
            or receipt.get("suite_id") != SUITE or suite.get("suite_id") != SUITE
            or receipt.get("suite_spec_sha256") != suite_spec_digest(suite)
            or receipt.get("backend") != backend or receipt.get("options") != OPTIONS
            or receipt.get("status") != "QUALIFICATION_RECORDED_NOT_PROMOTED"
            or receipt.get("performance_certified") is not False):
        raise ValueError("qualification receipt identity mismatch")
    timeout, watchdog, cap = (receipt[k] for k in
        ("timeout_seconds", "watchdog_seconds", "screening_cap_seconds"))
    if (type(timeout) is not int or type(watchdog) is not int
            or type(cap) not in (int, float) or not math.isfinite(cap)
            or not 0 < timeout < watchdog or not 0 < cap <= watchdog):
        raise ValueError("invalid receipt screening limits")
    if suite.get("state") != "candidate-not-promoted":
        raise ValueError("not a candidate-only suite")
    cases = {c["id"]: c for c in suite["candidates"]}
    if len(cases) != len(suite["candidates"]) or set(hashes) != set(cases):
        raise ValueError("invalid suite inventory")
    records = receipt.get("records", [])
    index = {r["case_id"]: r for r in records}
    if len(records) != len(index) or set(index) != set(cases):
        raise ValueError("full unique candidate qualification required")
    result = []
    for case_id, case in cases.items():
        record = index[case_id]
        independent = record["oracle"]
        validate_oracle(independent, hashes[case_id])
        decision = qualify(case, backend, hashes[case_id], record["observations"],
                           independent, max_seconds=cap)
        if decision != record["decision"]:
            raise ValueError("stored decision differs from recomputed qualification")
        if decision["status"] != "READY_FOR_SIMULATION_PILOT":
            continue
        verdict = record["observations"][0]["verdict"]
        for solver in decision["arms"]:
            result.append(dict(case_id=case_id, backend=backend, solver=solver,
                               source_sha256=hashes[case_id], method=case["method"],
                               strategy=case["strategy"], route=decision["route"],
                               verdict=verdict, timeout=timeout))
    if not result:
        raise ValueError("no qualified Simulation candidate")
    return result
