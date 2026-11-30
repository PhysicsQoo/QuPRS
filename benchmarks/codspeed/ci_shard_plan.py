"""CI scheduling costs, never scientific CPU or native WallTime metrics."""
from __future__ import annotations

import math
import hashlib
import json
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


def load_assignment():
    path = Path(__file__).with_name("ci_shard_assignment.json")
    doc = json.loads(path.read_text())
    if doc.get("schema") != "quprs-ci-shard-assignment-v1":
        raise ValueError("Invalid scheduling plan schema")
    cases = doc["cases"]
    if len(cases) != 44:
        raise ValueError("Expected 44 pinned scheduling cases")
    original = {i: {} for i in range(5)}
    selected = {}
    for uri, row in cases.items():
        baseline, candidate = row["baseline_shard"], row["candidate_shard"]
        if type(baseline) is not int or baseline not in original or type(candidate) is not int or candidate not in original:
            raise ValueError("Invalid scheduling shard index")
        original[baseline][uri] = row["cost_us"]
        selected[uri] = candidate
    expected = plan_shards(original, expected=cases)["candidate_assignment"]
    expected = {uri: 1 - idx if idx < 2 else idx for uri, idx in expected.items()}
    if selected != expected:
        raise ValueError("Pinned assignment differs from reviewed deterministic LPT")
    digest = hashlib.sha256("\n".join(f"{uri}\t{selected[uri]}" for uri in sorted(selected)).encode()).hexdigest()
    if digest != doc["assignment_sha256"]:
        raise ValueError("Scheduling assignment digest mismatch")
    return selected


def select_shard(nodeids, shard):
    assignment = load_assignment()
    if type(shard) is not int or not 0 <= shard < 5:
        raise ValueError("Invalid cost-aware shard")
    if len(nodeids) != len(set(nodeids)) or set(nodeids) != set(assignment):
        raise ValueError("Cost-aware collection differs from pinned 44-case suite")
    return {uri for uri in nodeids if assignment[uri] == shard}
