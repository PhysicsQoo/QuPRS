"""Audit cross-instrument CodSpeed identity without manufacturing timings."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "sha_audit", ROOT / "scripts/report_codspeed_cross_instrument.py"
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
from benchmarks.codspeed.case_registry import NATIVE_IDS, QASM261_WALLTIME_CASE_IDS

SHA = "a" * 40
BASE = "b" * 40


def fixture_tree(tmp_path, monkeypatch, *, bad_sha=False, omit_case=False):
    from _benchmark_cases import FEYNMAN_CASES, MQT_CASES
    ids = [
        f"test/test_Feynman.py::test_all_benchmarks[{name}-{strategy}-{reverse}-{backend}]"
        for name, strategy, reverse in FEYNMAN_CASES for backend in ("python", "rust")
    ] + [
        f"test/test_MQT.py::test_all_benchmarks[{name}-{strategy}-{reverse}-{solver}-{backend}]"
        for name, strategy, reverse in MQT_CASES for solver in ("gpmc", "ganak")
        for backend in ("python", "rust")
    ]
    assert len(ids) == 32
    for shard in range(5):
        folder = tmp_path / f"quprs-sha-simulation-{shard}"
        folder.mkdir()
        entries = [{"uri": key, "stats": {"cpu_total_ns": (shard + 1) * 10}}
                   for pos, key in enumerate(ids) if pos % 5 == shard]
        if omit_case and shard == 2:
            entries.pop()
        raw = json.dumps({"instrument": {"type": "cpu"}, "benchmarks": entries}).encode()
        (folder / f"simulation-{shard}.json").write_bytes(raw)
        (folder / "manifest.json").write_text(json.dumps({
            "schema": "quprs-codspeed-sha-v2",
            "sha": BASE if bad_sha and shard == 0 else SHA,
            "fixture_revision_sha": SHA,
            "measurement_status": "uploaded_by_codspeed_action",
            "family": "simulation-shard", "instrument": "simulation",
            "shard": shard, "num_shards": 5,
            "measurement_sha256": hashlib.sha256(raw).hexdigest(),
        }))
    native = tmp_path / "quprs-sha-rust-core-simulation"
    native.mkdir()
    (native / "manifest.json").write_text(json.dumps({
        "schema": "quprs-codspeed-sha-v2", "sha": SHA,
        "fixture_revision_sha": SHA,
        "measurement_status": "uploaded_by_codspeed_action",
        "family": "rust-core", "instrument": "simulation",
        "expected_ids": list(NATIVE_IDS),
    }))
    wall = tmp_path / "walltime-report"
    wall.mkdir()
    cases = []
    for case in ("vqe4_gpmc", "qaoa7_gpmc", "qft16_gpmc",
                 "grover4_ganak", "vqe4_ganak", "vqe4_gpmc_python",
                 "vqe4_ganak_python", *sorted(QASM261_WALLTIME_CASE_IDS)):
        cases.append({
            "case": case, "base_median_ms": 900, "head_median_ms": 880,
            "change_percent": -2.0, "verdict_base": "equivalent",
            "verdict_head": "equivalent", "performance_comparable": True,
            "solver_invoked_base": True, "solver_invoked_head": True,
        })
    (wall / "paired-walltime-report.json").write_text(json.dumps({
        "base_sha": BASE, "head_sha": SHA, "status": "PRECISION_LIMITED",
        "errors": [], "cases": cases,
    }))


def test_reports_same_sha_without_certifying_precision_limited(tmp_path, monkeypatch):
    fixture_tree(tmp_path, monkeypatch)
    output = module.produce(tmp_path, SHA, BASE)
    assert output["five_shard_canonical_count"] == 32
    assert output["native_core_expected_count"] == len(NATIVE_IDS)
    assert output["walltime_paired_cases"] == 10
    assert output["scientific_status"] == "PRECISION_LIMITED"
    assert output["performance_certified"] is False
    assert {row["case"] for row in output["cross_instrument_rows"]} == {
        "vqe4_gpmc", "qaoa7_gpmc", "qft16_gpmc"
    }


@pytest.mark.parametrize("corruption, expected", [
    ({"bad_sha": True}, "wrong SHA"),
    ({"omit_case": True}, "original 32 CodSpeed benchmark identities changed"),
])
def test_source_identity_and_missing_case_block_cross_report(tmp_path, monkeypatch,
                                                              corruption, expected):
    fixture_tree(tmp_path, monkeypatch, **corruption)
    with pytest.raises(ValueError, match=expected):
        module.produce(tmp_path, SHA, BASE)


def test_additive_qasm261_12_uris_coexist_with_legacy_32(tmp_path, monkeypatch):
    from benchmarks.codspeed.simulation_addon import (
        QASM261_COUNT, QASM261_NODE_PREFIX, BACKENDS,
    )
    QASM261_URIS = tuple(
        f"{QASM261_NODE_PREFIX}[q261_{case}_gpmc_{backend}]"
        for case in ("ghz32", "graphstate16", "grover4", "qaoa7", "qft16", "vqe4")
        for backend in BACKENDS
    )
    QASM261_SHA256 = "59d46eb951ca5280fddd19000ca14bfc45a71ea22717b178e76b76fd715e9a18"
    fixture_tree(tmp_path, monkeypatch)
    # Reconstruct a complete expanded suite without overwriting legacy data.
    for shard in range(5):
        folder = tmp_path / f"quprs-sha-simulation-{shard}"
        json_file = folder / f"simulation-{shard}.json"
        current = json.loads(json_file.read_text())
        current["benchmarks"].extend(
            {"uri": uri, "stats": {"cpu_total_ns": 55}}
            for i, uri in enumerate(QASM261_URIS) if i % 5 == shard
        )
        raw = json.dumps(current).encode()
        json_file.write_bytes(raw)
        meta_file = folder / "manifest.json"
        meta = json.loads(meta_file.read_text())
        meta["measurement_sha256"] = hashlib.sha256(raw).hexdigest()
        meta["simulation_addon"] = {
            "suite": "qiskit-2.6.1-opt0-v2-cpu",
            "count": 12, "identity_sha256": QASM261_SHA256,
        }
        meta_file.write_text(json.dumps(meta))
    output = module.produce(tmp_path, SHA, BASE)
    assert output["five_shard_canonical_count"] == 32
    assert output["qasm261_addon_count"] == 12
    assert output["simulation_total_count"] == 44
    assert len(output["simulation_uris"]) == 44
    # Missing even one modern URI fails; archive 32 do not hide incomplete 12.
    first = tmp_path / "quprs-sha-simulation-0" / "simulation-0.json"
    contents = json.loads(first.read_text())
    contents["benchmarks"] = [
        x for x in contents["benchmarks"]
        if x["uri"] != QASM261_URIS[0]
    ]
    raw = json.dumps(contents).encode()
    first.write_bytes(raw)
    metadata = first.parent / "manifest.json"
    row = json.loads(metadata.read_text())
    row["measurement_sha256"] = hashlib.sha256(raw).hexdigest()
    metadata.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="incomplete QASM261"):
        module.produce(tmp_path, SHA, BASE)


def test_missing_walltime_is_baseline_only(tmp_path, monkeypatch):
    fixture_tree(tmp_path, monkeypatch)
    result = module.produce(tmp_path, SHA, "")
    assert result["scientific_status"] == "BASELINE_ONLY"
    assert result["walltime_paired_cases"] == 0


def test_versioned_simulation_v3_dynamic_three_shards(tmp_path):
    from benchmarks.codspeed.suite_compat import suite_spec_digest, load_catalog
    suite = load_catalog()["suites"][1]
    names = [f"benchmarks/codspeed/test_curated.py::candidate[{i}]"
             for i in range(4)]
    for shard in range(3):
        directory = tmp_path / f"curated-{shard}"
        directory.mkdir()
        payload = json.dumps({"benchmarks": [
            {"uri": uri, "stats": {"cpu_total_ns": 123}}
            for i, uri in enumerate(names) if i % 3 == shard
        ]}).encode()
        (directory / f"simulation-{shard}.json").write_bytes(payload)
        record = {
            "schema": "quprs-codspeed-sha-v3", "family": "curated-cpu",
            "sha": SHA, "fixture_revision_sha": SHA,
            "measurement_status": "uploaded_by_codspeed_action",
            "instrument": "simulation",
            "suite_id": suite["suite_id"], "suite_version": suite["version"],
            "suite_spec_sha256": suite_spec_digest(suite),
            "measurement_scope": suite["measurement_scope"],
            "simulation_track_subprocess": False,
            "metric_units": "modeled_cpu_seconds",
            "runner_cohort": "linux-hosted-cpu-a",
            "shard": shard, "num_shards": 3,
            "measurement_sha256": hashlib.sha256(payload).hexdigest(),
        }
        (directory / "manifest.json").write_text(json.dumps(record))
    found = module.validate_curated_simulation(
        tmp_path, SHA, suite_id=suite["suite_id"], expected_uris=names,
    )
    assert set(found) == set(names)
    with pytest.raises(ValueError, match="incomplete candidate URI"):
        module.validate_curated_simulation(
            tmp_path, SHA, suite_id=suite["suite_id"],
            expected_uris=names+["unmeasured-case"],
        )
    (tmp_path / "curated-2" / "simulation-2.json").write_text("{}")
    with pytest.raises(ValueError, match="digest mismatch"):
        module.validate_curated_simulation(
            tmp_path, SHA, suite_id=suite["suite_id"], expected_uris=names,
        )


def test_cross_instrument_accepts_only_explicit_legacy_base_capability_gap(
    tmp_path, monkeypatch
):
    fixture_tree(tmp_path, monkeypatch)
    path = tmp_path / "walltime-report" / "paired-walltime-report.json"
    wall = json.loads(path.read_text())
    for row in wall["cases"]:
        if row["case"] in QASM261_WALLTIME_CASE_IDS:
            row.update(
                base_median_ms=None, change_percent=None, verdict_base=None,
                solver_invoked_base=None, solver_invoked_head=True,
                head_median_ms=880, performance_comparable=False,
                performance_comparison_tier="NOT_COMPARABLE_LEGACY_BASE",
                capability_reason="Legacy dev GPMC distance precision not proven to be 90",
            )
    wall.update(
        status="BASE_CAPABILITY_LIMITED",
        legacy_base_incomparable=sorted(QASM261_WALLTIME_CASE_IDS),
        paired_measured_cases=7,
        head_only_cases=3,
    )
    path.write_text(json.dumps(wall))
    result = module.produce(tmp_path, SHA, BASE)
    assert result["walltime_paired_cases"] == 7
    assert result["walltime_registered_cases"] == 10
    assert result["walltime_head_only_cases"] == 3
    assert result["scientific_status"] == "BASE_CAPABILITY_LIMITED"
    assert result["evidence_collection"] == "PARTIAL_LEGACY_BASE_CAPABILITY"
    assert len(result["cross_instrument_rows"]) == 3
    # Unknown/unproven reason is not a legitimate skip justification.
    bad = next(x for x in wall["cases"] if x["case"] == "q261_qft16_negative")
    bad["capability_reason"] = "arbitrary solver error"
    path.write_text(json.dumps(wall))
    with pytest.raises(ValueError, match="invalid legacy base capability"):
        module.produce(tmp_path, SHA, BASE)


@pytest.mark.parametrize("version", [1, 2, 3, 4, 5, 6, 7])
def test_solver_inclusive_migration_is_fail_closed(tmp_path, monkeypatch, version):
    current = version == 7
    from benchmarks.codspeed.simulation_addon import QASM261_COUNT, QASM261_URIS, QASM261_NODE_PREFIX, EQ_URIS, LEGACY_EQ_URIS, NEGATIVE_URIS, V3_NEGATIVE_URIS, BACKENDS
    from benchmarks.codspeed.solver_inclusive_scope import SUITE_ID, LEGACY_SUITE_ID, PREVIOUS_SUITE_ID, NEGATIVE_SUITE_ID, MIXED_SUITE_ID, PRIMARY_MIXED_SUITE_ID, PRIMARY_EQ_SUITE_ID, SUFFIX, canonical_uri
    from benchmarks.codspeed.suite_compat import load_catalog, suite_spec_digest
    fixture_tree(tmp_path, monkeypatch)
    selected_suite = {1: LEGACY_SUITE_ID, 2: PREVIOUS_SUITE_ID, 3: NEGATIVE_SUITE_ID, 4: MIXED_SUITE_ID, 5: PRIMARY_MIXED_SUITE_ID, 6: PRIMARY_EQ_SUITE_ID, 7: SUITE_ID}[version]
    suite = next(s for s in load_catalog()["suites"] if s["suite_id"] == selected_suite)
    addon_id = suite.get("addon_suite_id", "qiskit-2.6.1-opt0-v2-cpu")
    addon_uris = QASM261_URIS if current else tuple(sorted(EQ_URIS)) if version == 6 else tuple(
        f"{QASM261_NODE_PREFIX}[q261_{case}_{solver}_{backend}]"
        for case in {
            1: ("ghz32", "graphstate16", "grover4", "qaoa7", "qft16", "vqe4"),
            2: ("qnn4", "qwalk3", "grover4", "qaoa7", "qpeinexact8", "wstate4"),
            3: ("qnn4_negative", "qwalk3_negative", "grover4", "qaoa7", "qpeinexact8_negative", "wstate4_negative"),
            4: ("qnn4_legacy_eq", "qwalk3_negative", "grover4", "qaoa7", "qpeinexact8_negative", "wstate8_legacy_eq"),
            5: ("qnn4_legacy_eq", "qwalk3_negative", "qpeinexact8_negative", "wstate8_legacy_eq"),
        }[version]
        for solver in (("gpmc", "rawmocs") if version == 5 else ("gpmc",))
        for backend in BACKENDS
    )
    addon_digest = suite["canonical_addon_identity_sha256"]
    negative_uris = V3_NEGATIVE_URIS if version == 3 else NEGATIVE_URIS if version in (4, 5, 7) else frozenset()
    eq_uris = EQ_URIS if version >= 6 else LEGACY_EQ_URIS if version >= 4 else frozenset()

    def rewrite(shard, mutate_payload=lambda x: None, mutate_manifest=lambda x: None):
        folder = tmp_path / f"quprs-sha-simulation-{shard}"
        p = folder / f"simulation-{shard}.json"
        m = folder / "manifest.json"
        decoded, record = json.loads(p.read_text()), json.loads(m.read_text())
        mutate_payload(decoded)
        mutate_manifest(record)
        raw = json.dumps(decoded).encode()
        p.write_bytes(raw)
        record["measurement_sha256"] = hashlib.sha256(raw).hexdigest()
        m.write_text(json.dumps(record))

    for shard in range(5):
        def convert(decoded):
            if current:
                decoded["benchmarks"] = [r for r in decoded["benchmarks"]
                                         if not r["uri"].startswith("test/test_Feynman.py::")]
            decoded["benchmarks"].extend(
                {"uri": uri} for i, uri in enumerate(addon_uris) if i % 5 == shard)
            metadata = {}
            for row in decoded["benchmarks"]:
                original = row["uri"]
                if version >= 5 and original.startswith("test/test_MQT.py::"):
                    original = original.replace("-ganak-", "-rawmocs-")
                head, sep, tail = original.partition("[")
                uri = head + SUFFIX + sep + tail
                row["uri"] = uri
                metadata[uri] = {
                    "quprs_solver_invoked": original in negative_uris | eq_uris,
                    "quprs_requested_solver": ("none" if original.startswith("test/test_Feynman.py::")
                        else original.rsplit("-", 2)[-2] if original.startswith("test/test_MQT.py::")
                        else original.rsplit("_", 2)[-2]),
                    "quprs_verdict": "not_equivalent" if original in negative_uris else "equivalent",
                }
            decoded["quprs_verification"] = metadata

        def migrate(record):
            record.update(schema="quprs-codspeed-sha-v3", suite_id=selected_suite,
                suite_version=suite["version"], suite_spec_sha256=suite_spec_digest(suite),
                measurement_scope=suite["measurement_scope"], simulation_track_subprocess=True,
                metric_units="modeled_cpu_seconds", runner_cohort="test",
                simulation_addon={"suite": addon_id,
                    "count": suite.get("addon_case_count", 12), "identity_sha256": addon_digest})

        rewrite(shard, convert, migrate)

    assert len(module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)) == suite["case_count"]
    if not current:
        with pytest.raises(ValueError, match="required solver-inclusive"):
            module.validate_simulation(tmp_path, SHA, require_solver_inclusive=True)
    # Read-only historical reports remain valid, but never satisfy the new gate.
    folder = tmp_path / "quprs-sha-simulation-0"
    manifest = folder / "manifest.json"
    payload = folder / "simulation-0.json"
    saved_manifest, saved_payload = manifest.read_bytes(), payload.read_bytes()
    if current:
        # Both active EQ and NEQ cohorts must invoke WMC.
        for uris, wrong_verdict, expected in (
            (eq_uris, "not_equivalent", "equivalence"),
            (negative_uris, "equivalent", "negative"),
        ):
            shard = next(i % 5 for i, uri in enumerate(addon_uris) if uri in uris)
            case_folder = tmp_path / f"quprs-sha-simulation-{shard}"
            case_manifest = case_folder / "manifest.json"
            case_payload = case_folder / f"simulation-{shard}.json"
            old_m, old_p = case_manifest.read_bytes(), case_payload.read_bytes()

            def mutate_case(d, **changes):
                row = next(row for uri, row in d["quprs_verification"].items()
                           if canonical_uri(uri) in uris)
                row.update(**changes)

            for changes in ({"quprs_verdict": wrong_verdict}, {"quprs_solver_invoked": False}):
                rewrite(shard, mutate_payload=lambda d: mutate_case(d, **changes))
                with pytest.raises(ValueError, match=f"expected decisive {expected} with WMC invocation"):
                    module.validate_simulation(tmp_path, SHA, require_solver_inclusive=True)
                case_manifest.write_bytes(old_m)
                case_payload.write_bytes(old_p)
    rewrite(0, mutate_manifest=lambda m: m.pop("simulation_addon"))
    with pytest.raises(ValueError, match=f"requires all {suite['case_count']}"):
        module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)
    manifest.write_bytes(saved_manifest)
    payload.write_bytes(saved_payload)
    rewrite(0, mutate_payload=lambda d: d["quprs_verification"].clear())
    with pytest.raises(ValueError, match="missing per-case solver invocation"):
        module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)
    manifest.write_bytes(saved_manifest)
    payload.write_bytes(saved_payload)
    rewrite(0, mutate_payload=lambda d: next(r for uri,r in d["quprs_verification"].items() if uri.startswith("test/test_MQT.py::")).update(quprs_verdict="not_equivalent"))
    with pytest.raises(ValueError, match="unqualified negative"):
        module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)
    manifest.write_bytes(saved_manifest)
    payload.write_bytes(saved_payload)
    def limited(d):
        row = next(r for uri,r in d["quprs_verification"].items() if uri.startswith("test/test_MQT.py::"))
        row.update(quprs_verdict="Timeout", quprs_completion="RESOURCE_LIMITED",
                   quprs_completed_verification_sample=False, quprs_solver_invoked=None)
    rewrite(0, mutate_payload=limited)
    outcomes = {}
    assert len(module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current, outcomes=outcomes)) == suite["case_count"]
    assert sum(row["classification"]=="RESOURCE_LIMITED" for row in outcomes.values()) == 1
    rewrite(0, mutate_payload=lambda d: next(r for uri,r in d["quprs_verification"].items() if uri.startswith("test/test_MQT.py::")).update(quprs_completed_verification_sample=True))
    with pytest.raises(ValueError, match="invalid completion classification"):
        module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)
    manifest.write_bytes(saved_manifest)
    payload.write_bytes(saved_payload)
    rewrite(0, mutate_manifest=lambda m: m.update(schema="quprs-codspeed-sha-v2"))
    with pytest.raises(ValueError, match="mixed Simulation measurement scopes"):
        module.validate_simulation(tmp_path, SHA, require_solver_inclusive=current)


def test_optional_solver_cpu_uses_only_legacy_logical_cohort(tmp_path, monkeypatch):
    fixture_tree(tmp_path, monkeypatch)
    for name in ("quprs-sha-solver-cpu", "quprs-sha-rawmocs-cpu-python"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "manifest.json").write_text("{}")
        (folder / "solver-cpu.json").write_text("{}")
    calls = []
    def check(folder, family, mode, sha, suffix, expected):
        calls.append((folder, family, mode, sha, suffix, expected))
        return []
    monkeypatch.setattr(module, "validate_optional_export", check)
    module.produce(tmp_path, SHA, BASE, require_solver_cpu=True)
    assert calls == [(tmp_path / "quprs-sha-solver-cpu", "solver-cpu",
                      "simulation", SHA, "solver-cpu.json", 7)]
