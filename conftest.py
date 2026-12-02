"""Exact-SHA CodSpeed case identity export without replacing its timing engine.

CPU Simulation results are measured and uploaded by the CodSpeed runner, not by
pytest-codspeed.get_result_dict(). This hook records only completed case IDs.
WallTime includes numeric instrument data and keeps its first-party records.
"""
import json
import os
from pathlib import Path

import pytest

_EXECUTED = []
_VERIFICATION = {}
_CI_PHASES = {}


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(session, config, items):
    shard = os.environ.get("QUPRS_CODSPEED_COST_SHARD")
    if shard is None:
        return
    if not config.getoption("--codspeed", default=False):
        raise pytest.UsageError("Cost-aware partition requires CodSpeed")
    from benchmarks.codspeed.ci_shard_plan import current_plan, select_shard
    nodeids = [item.nodeid for item in items]
    plan = current_plan(nodeids)
    session.config._quprs_adaptive_shard_plan = plan
    selected = select_shard(nodeids, int(shard), plan=plan)
    deselected = [item for item in items if item.nodeid not in selected]
    items[:] = [item for item in items if item.nodeid in selected]
    config.hook.pytest_deselected(items=deselected)


@pytest.hookimpl
def pytest_runtest_logreport(report):
    if os.environ.get("QUPRS_CODSPEED_CI_ELAPSED") == "1" and report.passed:
        from benchmarks.codspeed.ci_shard_plan import duration_us
        phases = _CI_PHASES.setdefault(report.nodeid, {})
        if report.when in phases:
            raise RuntimeError("Duplicate CI elapsed phase")
        phases[report.when] = duration_us(report.duration)
    if report.when == "call" and report.passed:
        _EXECUTED.append(report.nodeid)
        props = dict(report.user_properties)
        if "quprs_solver_invoked" in props:
            _VERIFICATION[report.nodeid] = {key: props[key] for key in (
                "quprs_solver_invoked", "quprs_requested_solver", "quprs_verdict")}
            for key in ("quprs_completion", "quprs_completed_verification_sample"):
                if key in props:
                    _VERIFICATION[report.nodeid][key] = props[key]



@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    destination = os.environ.get("QUPRS_CODSPEED_EXPORT")
    if (not destination or session.config.getoption("--collect-only", default=False)
            or not session.config.getoption("--codspeed", default=False)):
        return
    from pytest_codspeed.plugin import get_plugin

    result = get_plugin(session.config).instrument.get_result_dict()
    if not isinstance(result, dict):
        raise RuntimeError("CodSpeed instrument metadata was not a dictionary")
    if not isinstance(result.get("benchmarks"), list):
        # The CodSpeed CPU/Memory runner collects the numerical results outside
        # pytest. Never manufacture CPU cost from wall time or a local stopwatch.
        result = dict(result)
        result["benchmarks"] = [
            {"uri": uri, "metric_location": "CodSpeed service",
             "measurement_provenance": "pytest_passed_case_identity_only"}
            for uri in _EXECUTED
        ]
        result["evidence_kind"] = "identity_only_no_local_cpu_metrics"
    if os.environ.get("QUPRS_SOLVER_INCLUSIVE_SIMULATION") == "1":
        result["quprs_verification"] = _VERIFICATION
    if os.environ.get("QUPRS_CODSPEED_CI_ELAPSED") == "1":
        from benchmarks.codspeed.ci_shard_plan import SCHEMA, validate_receipt
        receipt = {"schema": SCHEMA, "cases": _CI_PHASES}
        if exitstatus == 0:
            validate_receipt(receipt, _EXECUTED)
        result["quprs_ci_elapsed"] = receipt
        if os.environ.get("QUPRS_CODSPEED_COST_SHARD") is not None:
            result["quprs_adaptive_shard_plan"] = session.config._quprs_adaptive_shard_plan
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
