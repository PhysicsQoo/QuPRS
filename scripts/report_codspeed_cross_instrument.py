#!/usr/bin/env python3
"""One-commit CodSpeed evidence audit; no independent timing or estimated speedup.

This program joins measurements collected IN THIS WORKFLOW RUN only.  Separate
CodSpeed instruments are diagnostic axes, never a combined percentage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

CANONICAL_SHA = "7eb82617bf092c81c6a6bde6e8cd05cec9bab71879f17b2bf315c9c420c7c8ed"
QASM261_ADDON_SHA = "59d46eb951ca5280fddd19000ca14bfc45a71ea22717b178e76b76fd715e9a18"
QASM261_ADDON_COUNT = 12
QASM261_ADDON_ID = "qiskit-2.6.1-opt0-v2-cpu"
QASM261_PREFIX = "benchmarks/codspeed/test_mqt_qasm261_simulation.py::"
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmarks.codspeed.case_registry import (
    ALL_WALLTIME_CASE_IDS, QASM261_WALLTIME_CASE_IDS,
    CROSS_INSTRUMENT_MATCH, NATIVE_IDS, PYTHON_CORE_CASE_IDS,
)
from benchmarks.codspeed.suite_compat import (
    SuiteCompatibilityError, load_catalog, normalize_manifest, suite_spec_digest,
)
WALLTIME_CASES = len(ALL_WALLTIME_CASE_IDS)
NATIVE_CASES = len(NATIVE_IDS)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(folder, pattern):
    return sorted(folder.glob(pattern))


def load_provenance(folder, family, *, expected_sha, mode=None, count=1):
    files = collect(folder, "**/manifest.json")
    matches = [read(path) for path in files if read(path).get("family") == family
               and (mode is None or read(path).get("instrument") == mode)]
    if len(matches) != count:
        raise ValueError(f"{family}/{mode}: expected {count} SHA manifests, got {len(matches)}")
    for row in matches:
        # Preserve the legacy error contract used by v2 callers and tests.
        # A mismatched HEAD is the same security failure for both v2 and v3,
        # but must retain its original diagnostic ("wrong SHA").
        if row.get("sha") != expected_sha or row.get("fixture_revision_sha") != expected_sha:
            raise ValueError(f"{family}: wrong SHA or fixture identity")
        try:
            parsed = normalize_manifest(row)
        except SuiteCompatibilityError as exc:
            raise ValueError(f"{family}: incompatible manifest: {exc}") from exc
        if parsed["schema_version"] not in (2, 3):
            raise ValueError(f"{family}: unsupported provenance schema")
        if row.get("measurement_status") != "uploaded_by_codspeed_action":
            raise ValueError(f"{family}: no confirmed CodSpeed action")
    return matches


from benchmarks.codspeed.solver_inclusive_scope import (
    SUITE_ID as SOLVER_INCLUSIVE_SUITE,
    LEGACY_SUITE_ID as LEGACY_INCLUSIVE_SUITE,
    PREVIOUS_SUITE_ID as PREVIOUS_INCLUSIVE_SUITE,
    NEGATIVE_SUITE_ID as NEGATIVE_INCLUSIVE_SUITE,
    MIXED_SUITE_ID as MIXED_INCLUSIVE_SUITE,
    PRIMARY_MIXED_SUITE_ID as PRIMARY_MIXED_INCLUSIVE_SUITE,
    PRIMARY_EQ_SUITE_ID as PRIMARY_EQ_INCLUSIVE_SUITE,
    canonical_uri,
)
from benchmarks.codspeed.outcome import classify
from benchmarks.codspeed.simulation_addon import EQ_URIS, LEGACY_EQ_URIS, NEGATIVE_URIS, V3_NEGATIVE_URIS


def validate_simulation(folder, sha, *, require_solver_inclusive=False, ci_costs=None, adaptive_plans=None, outcomes=None):
    entries = load_provenance(folder, "simulation-shard", expected_sha=sha, count=5)
    scopes = {normalize_manifest(entry)["suite_id"] for entry in entries}
    if len(scopes) != 1:
        raise ValueError("mixed Simulation measurement scopes")
    inclusive = scopes in ({SOLVER_INCLUSIVE_SUITE}, {LEGACY_INCLUSIVE_SUITE}, {PREVIOUS_INCLUSIVE_SUITE}, {NEGATIVE_INCLUSIVE_SUITE}, {MIXED_INCLUSIVE_SUITE}, {PRIMARY_MIXED_INCLUSIVE_SUITE}, {PRIMARY_EQ_INCLUSIVE_SUITE})
    suite = next((s for s in load_catalog()["suites"] if s["suite_id"] in scopes), {})
    case_count = suite.get("case_count", 44) if inclusive else 32 + QASM261_ADDON_COUNT
    canonical_count = suite.get("legacy_case_count", 32)
    addon_count = suite.get("addon_case_count", QASM261_ADDON_COUNT)
    if require_solver_inclusive and scopes != {SOLVER_INCLUSIVE_SUITE}:
        raise ValueError("required solver-inclusive Simulation scope absent")
    if inclusive and any(entry.get("simulation_track_subprocess") is not True for entry in entries):
        raise ValueError("solver-inclusive tracking contract missing")
    found = set()
    measurements = {}
    for entry in entries:
        idx = entry["shard"]
        if idx is None or entry["num_shards"] != 5 or idx in found:
            raise ValueError("five shard IDs must be exactly unique 0..4")
        found.add(idx)
        raw = collect(folder, f"**/simulation-{idx}.json")
        if len(raw) != 1:
            raise ValueError(f"shard {idx}: missing or duplicated instrument export")
        payload = raw[0].read_bytes()
        if hashlib.sha256(payload).hexdigest() != entry["measurement_sha256"]:
            raise ValueError(f"shard {idx}: instrument output does not match manifest")
        decoded = json.loads(payload)
        if not isinstance(decoded.get("benchmarks"), list):
            raise ValueError(f"shard {idx}: missing original instrument benchmarks")
        if ci_costs is not None:
            from benchmarks.codspeed.ci_shard_plan import validate_receipt
            ci_costs[idx] = validate_receipt(decoded.get("quprs_ci_elapsed"),
                                             [r.get("uri") for r in decoded["benchmarks"]])
        if adaptive_plans is not None:
            plan = decoded.get("quprs_adaptive_shard_plan")
            if not isinstance(plan, dict):
                raise ValueError(f"shard {idx}: missing adaptive plan")
            adaptive_plans[idx] = plan
        if inclusive:
            metadata = decoded.get("quprs_verification")
            expected = {r.get("uri") for r in decoded["benchmarks"]}
            if not isinstance(metadata, dict) or set(metadata) != expected:
                raise ValueError("missing per-case solver invocation receipts")
            for uri, row in metadata.items():
                verdict = row.get("quprs_verdict")
                classification = classify(verdict)
                if "quprs_solver_invoked" not in row:
                    raise ValueError(f"{uri}: missing solver invocation classification")
                invoked = row["quprs_solver_invoked"]
                if type(invoked) is not bool and not (invoked is None and classification != "DECISIVE"):
                    raise ValueError(f"{uri}: missing solver invocation classification")
                # Accept old decisive receipts for historical replay, but never
                # admit an incomplete outcome without explicit new provenance.
                if classification != "DECISIVE" or "quprs_completion" in row or "quprs_completed_verification_sample" in row:
                    if (row.get("quprs_completion") != classification or
                            row.get("quprs_completed_verification_sample") is not (classification == "DECISIVE")):
                        raise ValueError(f"{uri}: invalid completion classification")
                if row.get("quprs_requested_solver") not in {"none", "gpmc", "ganak", "rawmocs"}:
                    raise ValueError(f"{uri}: invalid solver identity")
                if row["quprs_solver_invoked"] and row["quprs_requested_solver"] == "none":
                    raise ValueError(f"{uri}: untracked solver identity")
                # Match the declared solver to the original collected identity.
                original = canonical_uri(uri)
                if original.startswith("test/test_Feynman.py::"):
                    requested = "none"
                elif original.startswith(QASM261_PREFIX):
                    requested = original.rsplit("_", 2)[-2]
                elif original.startswith("test/test_MQT.py::"):
                    requested = original.rsplit("-", 2)[-2]
                else:
                    raise ValueError(f"{uri}: unexpected scope identity")
                if row["quprs_requested_solver"] != requested:
                    raise ValueError(f"{uri}: requested solver differs from case identity")
                # The existing MQT test independently checks these two
                # print-resolution limitations after the timed call. Do not
                # allow arbitrary negative verdicts into the positive suite.
                limited = (verdict == "not_equivalent" and requested == "ganak" and invoked is True
                    and original.startswith("test/test_MQT.py::")
                    and any(f"[{name}.qasm-" in original for name in (
                        "grover-noancilla_nativegates_ibm_qiskit_opt0_4",
                        "vqe_nativegates_ibm_qiskit_opt0_4")))
                expected_negative = (
                    (scopes in ({SOLVER_INCLUSIVE_SUITE}, {PRIMARY_MIXED_INCLUSIVE_SUITE}, {MIXED_INCLUSIVE_SUITE}) and original in NEGATIVE_URIS)
                    or (scopes == {NEGATIVE_INCLUSIVE_SUITE} and original in V3_NEGATIVE_URIS)
                )
                expected_eq = (
                    (scopes in ({SOLVER_INCLUSIVE_SUITE}, {PRIMARY_EQ_INCLUSIVE_SUITE}) and original in EQ_URIS)
                    or (scopes in ({PRIMARY_MIXED_INCLUSIVE_SUITE}, {MIXED_INCLUSIVE_SUITE}) and original in LEGACY_EQ_URIS)
                )
                if expected_eq and (verdict not in {"equivalent", "equivalent*"} or invoked is not True):
                    raise ValueError(f"{uri}: expected decisive equivalence with WMC invocation")
                if expected_negative and (verdict != "not_equivalent" or invoked is not True):
                    raise ValueError(f"{uri}: expected decisive negative with WMC invocation")
                if verdict == "not_equivalent" and not (limited or expected_negative):
                    raise ValueError(f"{uri}: unqualified negative verification result")
                if outcomes is not None:
                    outcomes[uri] = {"verdict": verdict, "classification": classification,
                                     "solver_invoked": invoked,
                                     "completed_verification_sample": classification == "DECISIVE" and not limited,
                                     "known_external_print_limitation": limited}
        for result in decoded["benchmarks"]:
            uri = result.get("uri")
            if not isinstance(uri, str) or not uri.startswith((
                "test/test_Feynman.py::", "test/test_MQT.py::", QASM261_PREFIX
            )):
                raise ValueError(f"unexpected original CodSpeed benchmark: {uri}")
            if uri in measurements:
                raise ValueError(f"duplicate benchmark across shards: {uri}")
            measurements[uri] = result
    if found != set(range(5)):
        raise ValueError(f"incomplete canonical five-shard suite: {found}")
    canonical = [canonical_uri(uri) for uri in measurements] if inclusive else list(measurements)
    legacy = [uri for uri in canonical if uri.startswith(
        ("test/test_Feynman.py::", "test/test_MQT.py::"))]
    addon = [uri for uri in canonical if uri.startswith(QASM261_PREFIX)]
    digest = lambda rows: hashlib.sha256(
        "\n".join(sorted(rows)).encode("utf-8")
    ).hexdigest()
    if len(legacy) != canonical_count or digest(legacy) != suite.get("canonical_legacy_identity_sha256", CANONICAL_SHA):
        raise ValueError(f"incomplete canonical five-shard suite: original {canonical_count} CodSpeed benchmark identities changed")
    declared = [entry.get("simulation_addon") for entry in entries]
    if inclusive and (len(measurements) != case_count or any(x is None for x in declared)):
        raise ValueError(f"solver-inclusive scope requires all {case_count} original/additive identities")
    if any(x is not None for x in declared):
        expected = {"suite": suite.get("addon_suite_id", QASM261_ADDON_ID),
                    "count": addon_count,
                    "identity_sha256": suite.get("canonical_addon_identity_sha256", QASM261_ADDON_SHA)}
        if any(x != expected for x in declared):
            raise ValueError("QASM261 additive provenance mismatch across five shards")
        if len(addon) != addon_count or digest(addon) != expected["identity_sha256"]:
            raise ValueError(f"incomplete QASM261 additive {addon_count}-node Simulation identities")
        if len(measurements) != case_count:
            raise ValueError(f"incomplete canonical five-shard suite: expected {case_count} identities")
    elif addon or len(measurements) != 32:
        raise ValueError("unversioned Simulation cannot contain new/additive IDs")
    return measurements


def validate_curated_simulation(folder, sha, *, suite_id, expected_uris):
    """Validate opt-in v3 sharded exports; never substitute for legacy 32.

    Callers must supply independently collected benchmark URIs. The suite
    cannot pass by inventing its own expected set from the observed export.
    """
    catalog = load_catalog()
    suite = next(
        (item for item in catalog["suites"] if item["suite_id"] == suite_id),
        None,
    )
    if suite is None or suite["instrument"] != "simulation":
        raise ValueError("Missing registered Simulation suite")
    manifests = [
        (path, read(path)) for path in collect(folder, "**/manifest.json")
        if read(path).get("suite_id") == suite_id
    ]
    if not manifests:
        raise ValueError(f"{suite_id}: no measured v3 manifests")
    count = manifests[0][1].get("num_shards")
    if type(count) is not int or count <= 0 or len(manifests) != count:
        raise ValueError(f"{suite_id}: incomplete dynamic shard collection")
    expected_rows = tuple(expected_uris)
    expected = set(expected_rows)
    if not expected or len(expected) != len(expected_rows):
        raise ValueError("Expected benchmark URIs absent or duplicated")
    found_shards = set()
    measurements = {}
    spec_digest = suite_spec_digest(suite)
    for path, document in manifests:
        try:
            record = normalize_manifest(document)
        except SuiteCompatibilityError as exc:
            raise ValueError(f"{suite_id}: invalid manifest: {exc}") from exc
        shard = record["shard"]
        if (record["schema_version"] != 3 or document["sha"] != sha
                or document["fixture_revision_sha"] != sha
                or record["suite_spec_sha256"] != spec_digest
                or record["num_shards"] != count or shard in found_shards):
            raise ValueError(f"{suite_id}: SHA/suite/shard mismatch")
        found_shards.add(shard)
        raw_file = path.parent / f"simulation-{shard}.json"
        if not raw_file.is_file():
            raise ValueError(f"{suite_id}: missing shard instrument export")
        payload = raw_file.read_bytes()
        if hashlib.sha256(payload).hexdigest() != document.get("measurement_sha256"):
            raise ValueError(f"{suite_id}: instrument export digest mismatch")
        results = json.loads(payload).get("benchmarks")
        if not isinstance(results, list):
            raise ValueError(f"{suite_id}: invalid CodSpeed benchmark export")
        for result in results:
            uri = result.get("uri")
            if not isinstance(uri, str) or uri in measurements or uri not in expected:
                raise ValueError(f"{suite_id}: unexpected or duplicate benchmark {uri}")
            measurements[uri] = result
    if found_shards != set(range(count)) or set(measurements) != expected:
        raise ValueError(f"{suite_id}: incomplete candidate URI coverage")
    return measurements


def validate_walltime(folder, head_sha, base_sha):
    files = collect(folder, "**/paired-walltime-report.json")
    if len(files) != 1:
        raise ValueError(f"paired walltime: expected one report, got {len(files)}")
    report = read(files[0])
    if report.get("head_sha") != head_sha or report.get("base_sha") != base_sha:
        raise ValueError("WallTime source SHA differs from CPU and Rust core")
    cases = report.get("cases", [])
    if len(cases) != WALLTIME_CASES or report.get("errors"):
        raise ValueError("Solver-inclusive paired report incomplete or contains audit errors")
    if {row["case"] for row in cases} != ALL_WALLTIME_CASE_IDS:
        raise ValueError("Solver-inclusive case IDs missing/duplicated")
    legacy = []
    for row in cases:
        if row.get("performance_comparison_tier") == "NOT_COMPARABLE_LEGACY_BASE":
            if (row["case"] not in QASM261_WALLTIME_CASE_IDS
                    or row.get("capability_reason") !=
                    "Legacy dev GPMC distance precision not proven to be 90"
                    or row.get("base_median_ms") is not None
                    or row.get("change_percent") is not None
                    or row.get("solver_invoked_base") is not None
                    or row.get("solver_invoked_head") is not True
                    or row.get("performance_comparable") is not False
                    or not isinstance(row.get("head_median_ms"), (int, float))
                    or row["head_median_ms"] <= 0):
                raise ValueError(f"{row['case']}: invalid legacy base capability classification")
            legacy.append(row["case"])
        elif not row["solver_invoked_base"] or not row["solver_invoked_head"]:
            raise ValueError(f"{row['case']}: non-solver path in Solver-inclusive benchmark")
    if sorted(legacy) != report.get("legacy_base_incomparable", []):
        raise ValueError("Legacy base capability classification inconsistent with report")
    if len(legacy) + report.get("paired_measured_cases", len(cases)) != len(cases):
        raise ValueError("Legacy capability gap conflicts with paired count")
    return report



def validate_optional_export(folder, family, mode, sha, suffix, expected):
    metadata = load_provenance(folder, family, expected_sha=sha, mode=mode)[0]
    files = collect(folder, f"**/{suffix}")
    if len(files) != 1:
        raise ValueError(f"{family}/{mode}: expected one instrument export")
    blob = files[0].read_bytes()
    if hashlib.sha256(blob).hexdigest() != metadata.get("measurement_sha256"):
        raise ValueError(f"{family}/{mode}: instrument export SHA mismatch")
    record = json.loads(blob)
    values = record.get("benchmarks")
    if not isinstance(values, list) or len(values) != expected:
        raise ValueError(f"{family}/{mode}: expected {expected} directly measured identities")
    uris = [x.get("uri") for x in values]
    if len(set(uris)) != expected:
        raise ValueError(f"{family}/{mode}: duplicated measurement identities")
    return values


def cross_rows(simulation, walltime, outcomes=None):
    labels = CROSS_INSTRUMENT_MATCH
    joined = []
    for row in walltime["cases"]:
        case = row["case"]
        if case not in labels:
            continue
        matching = [key for key in simulation
                    if key.startswith("test/test_MQT.py::")
                    and labels[case] in key and key.endswith("-gpmc-rust]")]
        if len(matching) != 1:
            raise ValueError(f"missing/ambiguous same-SHA CPU and WallTime case {case}")
        observed = simulation[matching[0]]
        comparable = row["performance_comparable"] and (
            not outcomes or outcomes[matching[0]]["completed_verification_sample"])
        # Do not fabricate CPU seconds from an unrecognised instrument schema.
        joined.append({
            "case": case,
            "simulation_uri": matching[0],
            "simulation_raw_record": observed,
            "walltime_base_median_ms": row["base_median_ms"],
            "walltime_head_median_ms": row["head_median_ms"],
            "walltime_delta_percent": row["change_percent"],
            "verdict_base": row["verdict_base"], "verdict_head": row["verdict_head"],
            "comparable_verdict": comparable,
            "simulation_outcome": outcomes.get(matching[0]) if outcomes else None,
            "scope_note": ("Simulation includes child CPU; WallTime includes process startup, wait and Solver" if "_solver_inclusive_v1[" in matching[0] else "Simulation host CPU excludes subprocess; WallTime includes process startup and Solver"),
        })
    if len(joined) != 3:
        raise ValueError("Required VQE4/QAOA7/QFT16 same-SHA evidence missing")
    return joined


def produce(folder, sha, base_sha, *, require_solver_cpu=False, require_memory=False,
            require_cross_method=False, require_python_core=False, require_solver_inclusive=False,
            require_ci_elapsed=False, require_cost_partition=False):
    ci_costs = {} if require_ci_elapsed else None
    adaptive_plans = {} if require_cost_partition else None
    outcomes = {}
    sim = validate_simulation(folder, sha, require_solver_inclusive=require_solver_inclusive,
                              ci_costs=ci_costs, adaptive_plans=adaptive_plans, outcomes=outcomes)
    native = load_provenance(folder, "rust-core", expected_sha=sha, mode="simulation")[0]
    if len(native.get("expected_ids", [])) != NATIVE_CASES:
        raise ValueError("native Rust core IDs must equal its versioned manifest inventory")
    if require_memory:
        load_provenance(folder, "rust-core", expected_sha=sha, mode="memory")
    if require_python_core:
        validate_optional_export(folder, "python-core", "simulation", sha,
                                 "python-core-codspeed.json", len(PYTHON_CORE_CASE_IDS))
    if require_solver_cpu:
        # The manual legacy solver-only export is a separate logical cohort.
        # Do not search the Python API/other solver-cpu manifests for its bytes.
        validate_optional_export(folder / "quprs-sha-solver-cpu", "solver-cpu",
                                 "simulation", sha, "solver-cpu.json", 7)
    if require_cross_method:
        validate_optional_export(folder, "cross-method", "simulation", sha,
                                 "cross-method-simulation.json", 8)
        validate_optional_export(folder, "cross-method", "walltime", sha,
                                 "cross-method-walltime.json", 48)
    wall = validate_walltime(folder, sha, base_sha) if base_sha else None
    rows = cross_rows(sim, wall, outcomes) if wall else []
    incomplete = {uri: row for uri, row in outcomes.items()
                  if row["classification"] != "DECISIVE"}
    scientific_status = ("BASELINE_ONLY" if wall is None else
                         "PRECISION_LIMITED" if wall["status"] == "PRECISION_LIMITED" else wall["status"])
    addon_count = sum(uri.startswith(QASM261_PREFIX) for uri in sim)
    report = {
        "schema": "quprs-codspeed-cross-instrument-v2",
        "head_sha": sha, "base_sha": base_sha,
        "simulation_uris": sorted(sim),
        "simulation_scope": ("verification_cpu_subprocess_included" if all("_solver_inclusive_v1[" in uri for uri in sim) else "host_cpu_model_subprocess_excluded"),
        "five_shard_canonical_count": len(sim) - addon_count,
        "qasm261_addon_count": addon_count,
        "simulation_total_count": len(sim),
        "simulation_completed_verification_count": (sum(row["completed_verification_sample"] for row in outcomes.values()) if outcomes else None),
        "simulation_incomplete_count": len(incomplete) if outcomes else None,
        "simulation_print_limited_count": (sum(row["known_external_print_limitation"] for row in outcomes.values()) if outcomes else None),
        "simulation_incomplete_cases": incomplete,
        "simulation_outcomes": outcomes,
        "native_core_expected_count": NATIVE_CASES,
        "native_core_metrics": "CodSpeed service only; no fabricated local numeric result",
        "walltime_registered_cases": WALLTIME_CASES if wall else 0,
        "walltime_paired_cases": (wall.get("paired_measured_cases", WALLTIME_CASES)
                                  if wall else 0),
        "walltime_head_only_cases": (len(wall.get("legacy_base_incomparable", []))
                                     if wall else 0),
        "legacy_base_incomparable": (wall.get("legacy_base_incomparable", []) if wall else []),
        "optional_solver_cpu_count": 7 if require_solver_cpu else 0,
        "optional_python_core_count": len(PYTHON_CORE_CASE_IDS) if require_python_core else 0,
        "optional_cross_method_cpu_count": 8 if require_cross_method else 0,
        "optional_cross_method_walltime_count": 48 if require_cross_method else 0,
        "optional_rust_memory_count": NATIVE_CASES if require_memory else 0,
        "cross_instrument_rows": rows,
        "scientific_status": scientific_status,
        "evidence_collection": ("PARTIAL_LEGACY_BASE_CAPABILITY"
                                if wall and wall.get("legacy_base_incomparable")
                                else "COMPLETE"),
        "performance_certified": False,
        "limitations": [
            "No metrics from a different SHA or carried-forward CodSpeed results",
            "Native cargo-codspeed numerics must be reviewed in CodSpeed for this SHA",
            "Hosted WallTime is exploratory until stable Macro Runner variance is qualified",
            "CPU Simulation and WallTime are different instruments and cannot be subtracted",
        ],
    }
    if ci_costs is not None:
        from benchmarks.codspeed.ci_shard_plan import plan_shards, audit_adaptive_plans
        report["ci_shard_plan"] = plan_shards(ci_costs, expected=sim)
        if require_cost_partition:
            report["adaptive_shard_plan"] = audit_adaptive_plans(
                adaptive_plans, report["ci_shard_plan"]["baseline_assignment"], sha)
    elif require_cost_partition:
        raise ValueError("Cost-aware partition requires complete elapsed receipts")
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--artifacts", required=True, type=Path)
    p.add_argument("--head-sha", required=True)
    p.add_argument("--base-sha", default="")
    p.add_argument("--require-solver-inclusive", action="store_true")
    p.add_argument("--require-ci-elapsed", action="store_true")
    p.add_argument("--require-cost-partition", action="store_true")
    p.add_argument("--require-solver-cpu", action="store_true")
    p.add_argument("--require-memory", action="store_true")
    p.add_argument("--require-cross-method", action="store_true")
    p.add_argument("--require-python-core", action="store_true")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--summary", type=Path)
    a = p.parse_args()
    try:
        result = produce(a.artifacts, a.head_sha, a.base_sha,
                         require_solver_cpu=a.require_solver_cpu,
                         require_memory=a.require_memory,
                         require_cross_method=a.require_cross_method,
                         require_python_core=a.require_python_core,
                         require_solver_inclusive=a.require_solver_inclusive,
                         require_ci_elapsed=a.require_ci_elapsed,
                         require_cost_partition=a.require_cost_partition)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"CODEXPERIMENT_AUDIT_FAILED: {exc}", file=sys.stderr)
        return 1
    a.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown = [
        "## CodSpeed same-SHA cross-instrument v2",
        f"- HEAD: `{a.head_sha}`; base: `{a.base_sha or '(baseline only)'}`",
        f"- Canonical: {result['five_shard_canonical_count']} core CPU Simulation IDs plus "
        f"{result['qasm261_addon_count']} versioned QASM261 IDs across five shards",
        f"- Completed API verification: {result['simulation_completed_verification_count']}/{result['simulation_total_count']}; "
        f"incomplete: {result['simulation_incomplete_count']}; external print-limited: {result['simulation_print_limited_count']}",
        f"- Native Rust: {result['native_core_expected_count']} benchmark identities uploaded; numeric metrics only in CodSpeed",
        f"- Solver-inclusive: {result['walltime_paired_cases']} measured pairs "
        f"of {result['walltime_registered_cases']} registered cases; "
        f"{result['walltime_head_only_cases']} HEAD-only legacy base gaps",
        f"- Scientific status: **{result['scientific_status']}** (independent of CI collection)",
        "- Performance certified: **NO** (shared runner variance and external metrics)",
        "",
        "| Case | Base median WallTime (ms) | HEAD median (ms) | Matched verdict |",
        "|---|---:|---:|---|",
    ]
    for row in result["cross_instrument_rows"]:
        markdown.append(
            f"| {row['case']} | {row['walltime_base_median_ms']:.2f} | "
            f"{row['walltime_head_median_ms']:.2f} | "
            f"{row['verdict_base']} → {row['verdict_head']} |"
        )
    markdown += ["", "Simulation rows are in the JSON artifact, same SHA as the complete WallTime HEAD. "
                  "No CPU+WallTime arithmetic or cross-SHA metric carry-forward is performed.", ""]
    if a.summary:
        with a.summary.open("a", encoding="utf-8") as stream:
            stream.write("\n".join(markdown) + "\n")
    print("\n".join(markdown))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
