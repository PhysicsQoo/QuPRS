"""Stable migration contract tests; no network, solver or CodSpeed invocation."""
import json
from pathlib import Path

import pytest

from benchmarks.codspeed.suite_compat import (
    SuiteCompatibilityError, identity_digest, load_catalog, suite_spec_digest,
    measurement_comparability, normalize_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def old_manifest():
    return {"schema": "quprs-codspeed-sha-v2", "sha": SHA,
            "fixture_revision_sha": SHA, "family": "simulation-shard",
            "instrument": "simulation", "shard": 0, "num_shards": 5,
            "measurement_status": "uploaded_by_codspeed_action"}


def new_manifest():
    return {"schema": "quprs-codspeed-sha-v3", "sha": SHA,
            "fixture_revision_sha": SHA, "family": "curated-cpu",
            "instrument": "simulation", "shard": 0, "num_shards": 3,
            "measurement_status": "uploaded_by_codspeed_action",
            "suite_id": "quprs-curated-simulation-v2", "suite_version": 2,
            "suite_spec_sha256": suite_spec_digest(load_catalog()["suites"][1]), "runner_cohort": "hosted-linux",
            "measurement_scope": "solver_free_algorithm_cpu",
            "simulation_track_subprocess": False,
            "metric_units": "modeled_cpu_seconds"}


def test_suite_catalog_has_minimum_three_successor_minor_versions():
    catalog = load_catalog()
    policy = catalog["policy"]
    assert policy["initial_release"] == "0.14.0"
    assert policy["legacy_full_run_through"] == "0.17.0"
    assert policy["earliest_legacy_retirement"] == "0.18.0"
    assert policy["successor_minor_releases_min"] >= 3
    assert policy["coexistence_days_min"] >= 90
    legacy, proposed = catalog["suites"][:2]
    assert (legacy["case_count"], legacy["shard_count"]) == (32, 5)
    assert legacy["identity_sha256"] == (
        "7eb82617bf092c81c6a6bde6e8cd05cec9bab71879f17b2bf315c9c420c7c8ed")
    assert proposed["state"] == "candidate-not-promoted"
    assert len(proposed["candidates"]) == 9
    assert all(x["evidence"] == "PILOT_NEEDED" for x in proposed["candidates"])
    assert all(x["planned_cadence"] == "opt_in" for x in proposed["candidates"])
    assert len({x["id"] for x in proposed["candidates"]}) == 9
    for candidate in proposed["candidates"]:
        folder = "Feynman" if candidate["family"] == "feynman" else "MQTBench"
        assert (ROOT / "benchmarks" / folder / candidate["qasm"]).is_file()


def test_paper_table2_identity_matches_source_manifest_not_just_count():
    observed = json.loads(
        (ROOT / "benchmarks/codspeed/paper_difficulty.json").read_text(encoding="utf-8"))
    pinned = json.loads(
        (ROOT / "docs/development/paper-corpus-manifest.json").read_text(encoding="utf-8"))
    def normalized(key):
        if key.startswith("grover-noancilla_"):
            return key.replace("grover-noancilla_", "grover")
        if key.startswith("qwalk-noancilla_"):
            return key.replace("qwalk-noancilla_", "qwalk")
        return key.replace("_", "")
    actual = {row["id"] for row in observed["cases"]}
    expected = {normalized(row["id"]) for row in pinned["cohorts"]["table2_mqt"]["cases"]}
    assert len(actual) == len(expected) == 36
    assert actual == expected
    assert "graphstate64" in actual
    assert "wstate32" not in actual
    assert {row["id"] for row in observed["table3_only_cases"]} == {"wstate32"}
    assert pinned["additional_mqt_pair"]["id"] == "wstate_32"


def test_legacy_sha_v2_readable_and_not_reinterpreted():
    record = normalize_manifest(old_manifest())
    assert record["schema_version"] == 2
    assert record["simulation_track_subprocess"] is False
    assert record["num_shards"] == 5
    assert measurement_comparability(old_manifest(), old_manifest()) == (True, ())
    bad = {**old_manifest(), "num_shards": 3}
    with pytest.raises(SuiteCompatibilityError):
        normalize_manifest(bad)


def test_new_v3_dynamic_shards_are_safe_and_metrics_cannot_change_silently():
    new = new_manifest()
    assert normalize_manifest(new)["num_shards"] == 3
    assert measurement_comparability(new, dict(new)) == (True, ())
    for bad in (
        {**new, "metric_units": "wall_seconds"},
        {**new, "simulation_track_subprocess": True},
        {**new, "shard": 3},
        {**new, "suite_spec_sha256": ""},
        {**new, "fixture_revision_sha": "b" * 40},
    ):
        with pytest.raises(SuiteCompatibilityError):
            normalize_manifest(bad)


def test_old_and_new_or_changed_scope_are_incomparable():
    ok, difference = measurement_comparability(old_manifest(), new_manifest())
    assert not ok and ("schema_version" in difference or "suite_id" in difference)
    other = {**new_manifest(), "runner_cohort": "different-runner"}
    ok, difference = measurement_comparability(new_manifest(), other)
    assert not ok and "runner_cohort" in difference
    with pytest.raises(SuiteCompatibilityError):
        identity_digest(["duplicated", "duplicated"])


def test_v3_manifest_writer_preserves_legacy_and_pins_candidate_inputs(tmp_path, monkeypatch):
    from scripts import write_codspeed_sha_manifest as writer
    from benchmarks.codspeed.suite_compat import suite_spec_digest
    monkeypatch.setattr(writer, "git", lambda *args: SHA)
    # The fake checkout is deterministic; no actual timing or Solver execution.
    monkeypatch.setattr(writer, "measured_cpu_model", lambda: "test-cpu-model")
    monkeypatch.setenv("RUNNER_OS", "Linux")
    monkeypatch.setenv("RUNNER_ARCH", "X64")
    monkeypatch.setenv("ImageOS", "ubuntu24")
    monkeypatch.setenv("ImageVersion", "fixed")
    artifact = tmp_path / "simulation-1.json"
    artifact.write_text('{"benchmarks": [{"uri": "mock.case"}]}', encoding="utf-8")
    old = writer.write_manifest(tmp_path / "old.json", expected_sha=SHA,
                                family="simulation-shard", instrument="simulation",
                                shard=1, measurement=artifact)
    assert old["schema"] == "quprs-codspeed-sha-v2"
    assert old["num_shards"] == 5 and "suite_id" not in old
    new = writer.write_manifest(tmp_path / "new.json", expected_sha=SHA,
                                family="curated-cpu", instrument="simulation",
                                shard=1, num_shards=3,
                                suite_id="quprs-curated-simulation-v2",
                                measurement=artifact)
    assert new["schema"] == "quprs-codspeed-sha-v3"
    assert new["num_shards"] == 3
    assert new["suite_spec_sha256"] == suite_spec_digest(load_catalog()["suites"][1])
    assert len(new["candidate_fixture_sha256"]) == 9
    assert all(len(digests) == 2 for digests in new["candidate_fixture_sha256"].values())
    assert normalize_manifest(new)["num_shards"] == 3


def test_v3_writer_and_reader_fail_closed_on_bad_shards(tmp_path, monkeypatch):
    from scripts import write_codspeed_sha_manifest as writer
    monkeypatch.setattr(writer, "git", lambda *args: SHA)
    with pytest.raises(ValueError, match="shard count/index"):
        writer.write_manifest(tmp_path / "bad.json", expected_sha=SHA,
                              family="curated-cpu", instrument="simulation",
                              suite_id="quprs-curated-simulation-v2",
                              shard=3, num_shards=3)
    with pytest.raises(ValueError, match="fixed at five"):
        writer.write_manifest(tmp_path / "bad_legacy.json", expected_sha=SHA,
                              family="simulation-shard", instrument="simulation",
                              shard=0, num_shards=3)


def test_v3_spec_drift_cannot_reuse_original_baseline():
    from benchmarks.codspeed.suite_compat import suite_spec_digest
    suite = load_catalog()["suites"][1]
    a = new_manifest()
    a["suite_spec_sha256"] = suite_spec_digest(suite)
    assert normalize_manifest(a)["suite_id"] == suite["suite_id"]
    b = {**a, "suite_spec_sha256": "f" * 64}
    with pytest.raises(SuiteCompatibilityError, match="specification"):
        normalize_manifest(b)


def test_v3_suite_must_not_forge_instrument_or_subprocess_tracking():
    doc = new_manifest()
    assert normalize_manifest(doc)["instrument"] == "simulation"
    forged_walltime = {
        **doc, "instrument": "walltime", "metric_units": "wall_seconds",
        "simulation_track_subprocess": None,
    }
    with pytest.raises(SuiteCompatibilityError, match="instrument"):
        normalize_manifest(forged_walltime)
    forged_subprocess = {
        **doc, "simulation_track_subprocess": True,
        "measurement_scope": "solver_free_algorithm_cpu",
    }
    with pytest.raises(SuiteCompatibilityError):
        normalize_manifest(forged_subprocess)


def test_legacy_source_sha_contract_is_still_reported_to_existing_callers():
    from scripts import report_codspeed_cross_instrument as reporter
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as path:
        file = Path(path) / "manifest.json"
        bad = old_manifest()
        bad["sha"] = "c" * 40
        file.write_text(json.dumps(bad))
        with pytest.raises(ValueError, match="wrong SHA"):
            reporter.load_provenance(Path(path), "simulation-shard",
                                     expected_sha=SHA)


def test_solver_inclusive_scope_cannot_reuse_legacy():
    from benchmarks.codspeed.solver_inclusive_scope import SUITE_ID, canonical_uri
    suite = next(s for s in load_catalog()["suites"] if s["suite_id"] == SUITE_ID)
    doc = dict(new_manifest(), suite_id=SUITE_ID, suite_version=suite["version"],
               suite_spec_sha256=suite_spec_digest(suite),
               measurement_scope=suite["measurement_scope"], simulation_track_subprocess=True)
    assert normalize_manifest(doc)["simulation_track_subprocess"] is True
    # The workflow must resolve the live suite identity from the same source,
    # rather than stamping fresh measurements with an archived suite ID.
    workflow = (ROOT / ".github/workflows/codspeed.yml").read_text(encoding="utf-8")
    manifest_command = next(line for line in workflow.splitlines()
                            if "write_codspeed_sha_manifest.py" in line and "--family simulation-shard" in line)
    assert """--suite-id "$(python -c 'from benchmarks.codspeed.solver_inclusive_scope import SUITE_ID; print(SUITE_ID)')" """ in manifest_command
    assert not measurement_comparability(old_manifest(), doc)[0]
    with pytest.raises(ValueError):
        normalize_manifest(dict(doc, simulation_track_subprocess=False))
    assert canonical_uri("test/test_MQT.py::test_all_benchmarks_solver_inclusive_v1[case]") == "test/test_MQT.py::test_all_benchmarks[case]"
    with pytest.raises(ValueError):
        canonical_uri("test/test_MQT.py::test_all_benchmarks[case]")


def test_ci_shard_cost_receipt_is_exact_and_not_cpu_measurement():
    from benchmarks.codspeed.ci_shard_plan import SCHEMA, duration_us, validate_receipt
    receipt = {"schema": SCHEMA, "cases": {"case": {"setup": 1, "call": 10, "teardown": 2}}}
    assert validate_receipt(receipt, ["case"]) == {"case": 13}
    assert duration_us(0.001) == 1000
    for bad in (float("nan"), float("inf"), -1, True):
        with pytest.raises(ValueError):
            duration_us(bad)
    for bad in ({}, {"schema": SCHEMA, "cases": {}},
                {"schema": SCHEMA, "cases": {"case": {"call": 10}}},
                {"schema": SCHEMA, "cases": {"case": {"setup": 1, "call": -1, "teardown": 2}}}):
        with pytest.raises(ValueError):
            validate_receipt(bad, ["case"])


def test_ci_shard_plan_deterministic_preserves_44_identities():
    from benchmarks.codspeed.ci_shard_plan import plan_shards
    # Artificial skew is a planner unit test, not a measured speedup.
    shards = {i: {f"case-{n:02d}": (100 if i == 0 else 1)
                 for n in range(i, 44, 5)} for i in range(5)}
    expected = {uri for entries in shards.values() for uri in entries}
    report = plan_shards(shards, expected=expected)
    assert report["status"] == "ADVISORY_ONLY"
    assert report["case_count"] == 44
    assert set(report["candidate_assignment"]) == expected
    assert set(report["candidate_assignment"].values()) == set(range(5))
    assert max(report["candidate_shard_cost_us"]) < max(report["baseline_shard_cost_us"])
    assert report == plan_shards(dict(reversed(list(shards.items()))), expected=expected)
    with pytest.raises(ValueError):
        plan_shards({**shards, 1: {**shards[1], "case-00": 1}}, expected=expected)
    with pytest.raises(ValueError):
        plan_shards(shards, expected=expected - {"case-00"})


def test_adaptive_partition_accepts_new_and_retired_cases():
    from benchmarks.codspeed.ci_shard_plan import adaptive_plan, seed_costs, select_shard
    names = sorted(seed_costs())
    assert len(names) == 44
    original = adaptive_plan(names, [])
    changed = names[1:] + ["new-experiment-a", "new-experiment-b"]
    plan = adaptive_plan(changed, [])
    assert plan == adaptive_plan(list(reversed(changed)), [])
    assert names[0] not in plan["assignment"]
    assert plan["origins"]["new-experiment-a"] == "cold"
    subsets = [select_shard(changed, i, plan=plan) for i in range(5)]
    assert set.union(*subsets) == set(changed)
    assert sum(map(len, subsets)) == len(changed)
    assert set(original["assignment"]) == set(names)
    with pytest.raises(ValueError):
        select_shard(changed[:-1], 0, plan=plan)
    with pytest.raises(ValueError):
        adaptive_plan(changed + [changed[0]], [])
    with pytest.raises(ValueError):
        select_shard(changed, 5, plan=plan)


def test_manifest_writer_rejects_gpmc_source_marker_mismatch(tmp_path, monkeypatch):
    from scripts import gpmc_release_source_identity as identity
    from scripts import install_gpmc_release as installer
    from scripts import write_codspeed_sha_manifest as writer

    monkeypatch.setattr(writer, "git", lambda *args: SHA)
    marker = tmp_path / "release.txt"
    monkeypatch.setattr(identity, "MANIFEST", marker)
    pinned = installer.release_for("linux")[1]
    marker.write_text("# " + pinned + "\n", encoding="ascii")
    def write(path):
        return writer.write_manifest(path, expected_sha=SHA,
                                     family="solver-cpu", instrument="simulation")
    assert write(tmp_path / "right.json")["gpmc_release_source_sha"] == pinned
    marker.write_text("# " + ("0" * 39 + "1") + "\n", encoding="ascii")
    rejected = tmp_path / "wrong.json"
    with pytest.raises(ValueError, match="GPMC release source SHA mismatch"):
        write(rejected)
    assert not rejected.exists()
