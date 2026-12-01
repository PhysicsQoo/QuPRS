"""CI scheduling costs, never scientific CPU or native WallTime metrics."""
from __future__ import annotations

import math
import hashlib
import json
import os
import re
from pathlib import Path

SCHEMA = "quprs-ci-case-elapsed-v1"
PHASES = {"setup", "call", "teardown"}


def duration_us(seconds):
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid pytest phase duration")
    return round(seconds * 1_000_000)


def validate_receipt(receipt, expected):
    if not isinstance(receipt, dict) or receipt.get("schema") != SCHEMA:
        raise ValueError("Missing CI elapsed receipt")
    cases = receipt.get("cases")
    if not isinstance(cases, dict) or set(cases) != set(expected):
        raise ValueError("CI elapsed identities differ from measured shard")
    weights = {}
    for uri, phases in cases.items():
        if not isinstance(phases, dict) or set(phases) != PHASES:
            raise ValueError(f"{uri}: incomplete pytest phase durations")
        if any(type(value) is not int or value < 0 for value in phases.values()):
            raise ValueError(f"{uri}: invalid phase duration")
        weights[uri] = sum(phases.values())
    return weights


def plan_shards(shards, *, expected, shard_count=5):
    """Offline LPT candidate using one exact-run pytest elapsed receipt.

    Returns the unchanged assignment if LPT does not improve the predicted
    maximum. Reassignment is advisory until an independent CI comparison.
    """
    if set(shards) != set(range(shard_count)):
        raise ValueError("Incomplete scheduling shard set")
    baseline = {}
    weights = {}
    for idx, entries in sorted(shards.items()):
        if not entries:
            raise ValueError("Empty scheduling shard")
        for uri, value in entries.items():
            if uri in weights or type(value) is not int or value < 0:
                raise ValueError("Duplicate identity or invalid scheduling cost")
            weights[uri] = value
            baseline[uri] = idx
    if set(weights) != set(expected):
        raise ValueError("Scheduling suite identity mismatch")

    def totals(assignment):
        loads = [0] * shard_count
        for uri, idx in assignment.items():
            loads[idx] += weights[uri]
        return loads

    loads = [0] * shard_count
    counts = [0] * shard_count
    candidate = {}
    for uri in sorted(weights, key=lambda key: (-weights[key], key)):
        idx = min(range(shard_count), key=lambda i: (loads[i], counts[i], i))
        candidate[uri] = idx
        loads[idx] += weights[uri]
        counts[idx] += 1
    old = totals(baseline)
    if max(loads) >= max(old):
        candidate, loads = baseline, old
    return {
        "schema": "quprs-ci-shard-plan-v1",
        "status": "ADVISORY_ONLY",
        "unit": "pytest_report_duration_microseconds",
        "case_count": len(weights),
        "baseline_shard_cost_us": old,
        "candidate_shard_cost_us": loads,
        "baseline_assignment": baseline,
        "candidate_assignment": candidate,
        "case_cost_us": weights,
        "limitations": [
            "Instrumented pytest scheduling proxy; not CodSpeed CPU or native WallTime",
            "One runner cohort and run; no measured speedup or production reassignment",
            "Excludes job startup, artifact transfer, and fixed shard-specific work",
        ],
    }


def balanced_assignment(weights, reserve):
    """Deterministic LPT with a fixed per-shard non-measurement reserve."""
    if (len(reserve) != 5 or any(type(v) is not int or v < 0 for v in reserve)
            or any(type(v) is not int or v < 0 for v in weights.values())):
        raise ValueError("Invalid scheduling cost or reserve")
    loads, counts, result = list(reserve), [0] * 5, {}
    order = sorted(weights, key=lambda key: (-weights[key], key))
    for n, uri in enumerate(order):
        empty = [i for i in range(5) if counts[i] == 0]
        choices = empty if empty and len(order) - n == len(empty) else range(5)
        idx = min(choices, key=lambda i: (loads[i], counts[i], i))
        result[uri] = idx
        loads[idx] += weights[uri]
        counts[idx] += 1
    return result


# The checked-in v2 replay is an immutable cold-start observation, not an
# inventory or a manually maintained production partition.
RESERVE_US = [40_000_000, 0, 0, 0, 0]
MAX_HISTORY = 3
MAX_COST_US = 3_600_000_000
PLAN_SCHEMA = "quprs-adaptive-shard-plan-v1"


def seed_costs():
    doc = json.loads(Path(__file__).with_name("ci_shard_assignment.json").read_text())
    if doc.get("schema") != "quprs-ci-shard-assignment-v2":
        raise ValueError("Unknown historical scheduling seed")
    return validate_weights({uri: row["cost_us"] for uri, row in doc["cases"].items()})


def validate_weights(weights):
    if (not isinstance(weights, dict) or not 1 <= len(weights) <= 2000
            or any(not isinstance(uri, str) or not 1 <= len(uri) <= 2048
                   or type(cost) is not int or not 0 <= cost <= MAX_COST_US
                   for uri, cost in weights.items())):
        raise ValueError("Invalid historical scheduling weights")
    return weights


def validate_history(history):
    if not isinstance(history, list) or len(history) > MAX_HISTORY:
        raise ValueError("Invalid scheduling history")
    seen = set()
    for row in history:
        if (not isinstance(row, dict)
                or set(row) != {"run_id", "head_sha", "artifact_id", "zip_sha256", "weights"}
                or type(row["run_id"]) is not int or row["run_id"] <= 0
                or row["run_id"] in seen
                or type(row["artifact_id"]) is not int or row["artifact_id"] <= 0
                or not re.fullmatch(r"[0-9a-f]{40}", row["head_sha"])
                or not re.fullmatch(r"[0-9a-f]{64}", row["zip_sha256"])):
            raise ValueError("Invalid scheduling history provenance")
        validate_weights(row["weights"])
        seen.add(row["run_id"])
    return history


def adaptive_plan(nodeids, history=None, *, sha="", seed=None):
    """Plan the actual collected suite, never a historical list of identities.

    A historical receipt is only a scheduling hint; it cannot certify a
    current measurement or cause an unknown case to be omitted.
    """
    names = list(nodeids)
    if len(names) < 5 or len(names) != len(set(names)):
        raise ValueError("Adaptive partition requires at least five unique cases")
    validate_weights(dict.fromkeys(names, 0))
    history = validate_history([] if history is None else history)
    seed = seed_costs() if seed is None else seed
    if seed:
        validate_weights(seed)
    weights, origins = {}, {}
    for uri in sorted(names):
        observed = [row["weights"][uri] for row in history if uri in row["weights"]]
        if observed:
            weights[uri], origins[uri] = max(1, max(observed)), "recent"
        elif uri in seed:
            weights[uri], origins[uri] = max(1, seed[uri]), "seed"
    known = sorted(weights.values())
    # Conservative cold-case prior: 75th percentile of known current cases,
    # with a 1s floor, or 30s if the entire inventory is new.
    unknown = max(1_000_000, known[(3 * len(known) - 1) // 4]) if known else 30_000_000
    for uri in sorted(names):
        if uri not in weights:
            weights[uri], origins[uri] = unknown, "cold"
    assignment = balanced_assignment(weights, RESERVE_US)
    if set(assignment.values()) != set(range(5)):
        raise ValueError("Empty adaptive shard")
    digest = hashlib.sha256("\n".join(f"{uri}\t{assignment[uri]}" for uri in sorted(assignment)).encode()).hexdigest()
    return {"schema": PLAN_SCHEMA, "sha": sha, "history": history,
            "reserve_us": RESERVE_US, "weights_us": weights, "origins": origins,
            "assignment": assignment, "assignment_sha256": digest,
            "unknown_prior_us": unknown}


def current_plan(nodeids):
    raw = os.environ.get("QUPRS_CODSPEED_SHARD_HISTORY", "[]")
    return adaptive_plan(nodeids, json.loads(raw), sha=os.environ.get("HEAD_SHA", ""))


def select_shard(nodeids, shard, *, plan=None):
    names = list(nodeids)
    plan = current_plan(names) if plan is None else plan
    assignment = plan["assignment"]
    if type(shard) is not int or not 0 <= shard < 5:
        raise ValueError("Invalid cost-aware shard")
    if len(names) != len(set(names)) or set(names) != set(assignment):
        raise ValueError("Adaptive partition differs from collected suite")
    return {uri for uri in names if assignment[uri] == shard}


def audit_adaptive_plans(plans, actual, sha):
    if set(plans) != set(range(5)):
        raise ValueError("Missing adaptive plan receipt")
    plan = plans[0]
    if any(other != plan for other in plans.values()):
        raise ValueError("Mixed adaptive plans across shards")
    expected = adaptive_plan(actual, plan["history"], sha=sha)
    if plan != expected or plan["assignment"] != actual:
        raise ValueError("Actual measured shard identities differ from adaptive partition")
    return plan
