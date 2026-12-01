"""Bounded reference outcome policy; no production verdict reinterpretation."""
from __future__ import annotations

GANAK_CONTROLS = frozenset({"t1_neq", "hh1_eq"})
PRIMARY_SOLVERS = ("gpmc", "rawmocs")
CENSORED = {"Timeout": "REFERENCE_TIMEOUT", "unknown": "REFERENCE_UNKNOWN"}


def classify(case, solver, expected, verdict, invoked, *, reference_scope):
    if invoked is not True:
        raise ValueError("solver invocation not established")
    if solver not in (*PRIMARY_SOLVERS, "ganak"):
        raise ValueError("unexpected solver")
    if solver == "ganak":
        if not reference_scope or case not in GANAK_CONTROLS:
            raise ValueError("Ganak outside bounded reference scope")
        if verdict in CENSORED:
            return CENSORED[verdict], False
    wanted = {"equivalent", "equivalent*"} if expected == "positive" else {expected}
    if verdict not in wanted:
        raise ValueError(f"unexpected verdict {verdict} for {case}/{solver}")
    return "EXPECTED_VERDICT", True


def validate_row(row, expected, *, reference_scope):
    classification, comparable = classify(
        row["case_id"], row["solver"], expected, row["verdict"],
        row["solver_invoked"], reference_scope=reference_scope,
    )
    if (row["classification"] != classification
            or row["performance_comparable"] is not comparable):
        raise ValueError("outcome classification does not match original verdict")
    return comparable
