"""Qualification policy, not a benchmark instrument or release admission."""
from __future__ import annotations

import math
import re

PRIMARY = ("gpmc", "rawmocs")
POSITIVE = {"equivalent", "equivalent*"}
SCOPE = "native_elapsed_screening_only"
SUITE = "quprs-curated-e2e-simulation-v1"
QUALIFICATION_SCHEMA = "quprs-curated-e2e-qualification-v2"
OPTIONS = dict(rr_tolerance=1e-10, approximate_distance_tolerance=1e-8,
               wmc_phase_tolerance=1e-8, gpmc_precision_digits=30)


def route(row):
    if row.get("solver_invoked") is True:
        return "WMC_INVOKED"
    if row.get("solver_invoked") is False:
        if row.get("precision_reason") == "analytic_unweighted_tautology":
            return "ANALYTIC_WMC"
        return "SOLVER_FREE_HYBRID"
    raise ValueError("missing solver invocation provenance")


def qualify(case, backend, hashes, rows, *, max_seconds):
    if not math.isfinite(max_seconds) or max_seconds <= 0:
        raise ValueError("invalid screening cap")
    if (backend not in {"python", "rust"} or not isinstance(hashes, list)
            or len(hashes) != 2 or not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes)):
        raise ValueError("invalid backend or source identity")
    if case.get("expected_verdict") != "equivalent_or_phase":
        raise ValueError("unexpected positive source-pair expectation")
    if len(rows) != 2 or {r.get("solver") for r in rows} != set(PRIMARY):
        raise ValueError("primary pair missing or duplicated")
    base = dict(case_id=case["id"], backend=backend, source_sha256=hashes,
                method=case["method"], strategy=case["strategy"], scope=SCOPE,
                arms=[])
    for row in rows:
        if any(row.get(k) != base[k] for k in
               ("case_id", "backend", "source_sha256", "method", "strategy")):
            raise ValueError("observation identity mismatch")
        if row.get("status") != "COMPLETED":
            return dict(base, status="HOLD_EXECUTION", reason=row.get("status"))
        if row.get("verdict") not in POSITIVE:
            status = ("HOLD_RESOURCE_OR_UNKNOWN" if row.get("verdict") in
                      {"Timeout", "unknown", "MemoryOut"} else "HOLD_VERDICT")
            return dict(base, status=status, reason=row.get("verdict"))
        elapsed = row.get("elapsed_seconds")
        if (type(elapsed) not in (int, float) or not math.isfinite(elapsed)
                or elapsed < 0):
            raise ValueError("invalid observed screening cost")
    g, r = sorted(rows, key=lambda row: PRIMARY.index(row["solver"]))
    if g["verdict"] != r["verdict"]:
        return dict(base, status="HOLD_VERDICT_DRIFT")
    routes = [route(g), route(r)]
    if routes[0] != routes[1]:
        return dict(base, status="HOLD_ROUTE_DRIFT", routes=routes)
    base.update(route=routes[0], max_observed_seconds=max(x["elapsed_seconds"] for x in rows))
    if base["max_observed_seconds"] > max_seconds:
        return dict(base, status="HOLD_COST")
    # Both arms are screened once. Only genuine solver work expands the
    # recurring solver dimension; otherwise retain one canonical Hybrid arm.
    arms = list(PRIMARY) if routes[0] == "WMC_INVOKED" else [PRIMARY[0]]
    return dict(base, status="READY_FOR_SIMULATION_PILOT", arms=arms,
                source_expectation="equivalent_or_phase", independent_proof_claimed=False)
