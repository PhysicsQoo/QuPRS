"""Versioned native E2E inventory; direct counting is manual diagnostics."""
from benchmarks.codspeed.case_registry import RAWMOCS_MATRIX_SHORT, RAWMOCS_MATRIX_LONG

E2E_SCOPE = "E2E_ONLY_V2"
DIAGNOSTIC_SCOPE = "E2E_WITH_DIRECT_COUNT_DIAGNOSTICS_V2"
PRIMARY = ("gpmc", "rawmocs")
REFERENCE_CASES = ("hh1_eq", "t1_neq")
DIAGNOSTIC_GANAK = ("grover4", "vqe4")


def labels(*, extended, fairness):
    if type(extended) is not bool or type(fairness) is not bool or (extended and fairness):
        raise ValueError("invalid native scope selection")
    cases = RAWMOCS_MATRIX_SHORT + (RAWMOCS_MATRIX_LONG if extended else ())
    result = []
    for name, _, _, _, method, _ in cases:
        result.extend(f"e2e-{name}-{solver}" for solver in PRIMARY)
        if extended and method == "hybrid":
            result.extend(f"count-{name}-{solver}" for solver in PRIMARY)
        if extended and name in DIAGNOSTIC_GANAK:
            result.append(f"count-dialect-{name}-ganak")
        if fairness and name in REFERENCE_CASES:
            result.append(f"e2e-{name}-ganak-fair-v3")
    return sorted(result)


def validate_inventory(report, *, extended, fairness):
    expected = labels(extended=extended, fairness=fairness)
    cases = RAWMOCS_MATRIX_SHORT + (RAWMOCS_MATRIX_LONG if extended else ())
    if (report.get("measurement_scope") != (DIAGNOSTIC_SCOPE if extended else E2E_SCOPE)
            or report.get("measurement_labels") != expected
            or report.get("completed_output_count") != len(expected)
            or set(report.get("cases", {})) != {c[0] for c in cases}
            or report.get("ganak_timed_controls") != (list(REFERENCE_CASES) if fairness else [])
            or report.get("ganak_e2e_measurement") !=
               ("UNTIMED_SEMANTIC_ONLY" if extended else "EXCLUDED_REFERENCE_SCOPE")):
        raise ValueError("native measurement inventory mismatch")
    for name, _, _, _, _, expected_verdict in cases:
        row = report["cases"][name]
        verdicts = row.get("verdicts", {})
        wanted = {"equivalent", "equivalent*"} if expected_verdict == "positive" else {expected_verdict}
        if verdicts.get("gpmc") not in wanted or verdicts.get("rawmocs") != verdicts.get("gpmc"):
            raise ValueError("native primary verdict mismatch")
        expected_solvers = set(PRIMARY)
        if (fairness and name in REFERENCE_CASES) or (extended and name in DIAGNOSTIC_GANAK):
            expected_solvers.add("ganak")
        if set(verdicts) != expected_solvers:
            raise ValueError("unexpected native solver evidence")
        if not extended and ("counts" in row or "ganak_print_diagnostic" in row
                             or "cnf_sha256" in row):
            raise ValueError("diagnostic evidence mixed into E2E scope")
    return expected
