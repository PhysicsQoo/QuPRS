"""Twenty-four additive Hybrid rows: sixteen WMC EQ and eight WMC NEQ.

Each fixture uses GPMC and RaWMoCS on Python and Rust. The timed core
keeps 24 paired MQTBench rows; standalone Feynman RR stays in correctness CI.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from benchmarks.codspeed.solver_inclusive_scope import enabled, record_verification
from QuPRS import check_equivalence

from benchmarks.codspeed.simulation_addon import (
    BACKENDS, CORPUS_VERSION, EQ_CASE_IDS, LEGACY_EQ_CASE_IDS, NEGATIVE_CASE_IDS,
    OPTIMIZED_CORPUS, QASM261_CASES, QASM261_COUNT, QASM261_SUITE_ID, SOLVERS,
)

ROOT = Path(__file__).resolve().parents[2] / "benchmarks" / "MQTBench"


def verify_additive_pair(case_id, filename, strategy, reverse, solver, backend):
    original = ROOT / filename
    if case_id in NEGATIVE_CASE_IDS:
        target = ROOT / CORPUS_VERSION / "Random_Rotation" / filename
    elif case_id in LEGACY_EQ_CASE_IDS:
        target = ROOT / "h,ry,rz,cx" / filename
    else:
        target = ROOT / OPTIMIZED_CORPUS / "u3,cx" / filename
    if not original.is_file() or not target.is_file():
        raise FileNotFoundError(f"Unpinned QASM261 pair: {original}, {target}")
    left, right = (target, original) if reverse else (original, target)
    return check_equivalence(
        str(left), str(right), method="hybrid", strategy=strategy,
        tool_name=solver, backend=backend,
        timeout=999999 if os.environ.get("CODSPEED_ENV") else 60,
    )


_CASE_PARAMS = [
    pytest.param(case_id, filename, strategy, reverse, solver, backend,
                 id=f"q261_{case_id}_{solver}_{backend}")
    for case_id, filename, strategy, reverse in QASM261_CASES
    for solver in SOLVERS
    for backend in BACKENDS
]
assert len(_CASE_PARAMS) == QASM261_COUNT


@pytest.mark.parametrize(
    "case_id,filename,strategy,reverse,solver,backend", _CASE_PARAMS
)
def test_versioned_mqt_simulation(
    benchmark, case_id, filename, strategy, reverse, solver, backend, record_property,
):
    if not os.environ.get("CODSPEED_ENV") and not os.environ.get("QUPRS_QASM261_SIMULATION_SMOKE"):
        pytest.skip("Additive QASM261 Simulation runs under CodSpeed, not general pytest")

    result = benchmark(
        verify_additive_pair, case_id, filename, strategy, reverse, solver, backend,
    )
    record_verification(record_property, result, solver)
    verdict = str(result.equivalent)
    metadata = {
        "benchmark_suite": QASM261_SUITE_ID,
        "source_corpus": (CORPUS_VERSION if case_id in NEGATIVE_CASE_IDS else
                          "legacy-mqtbench" if case_id in LEGACY_EQ_CASE_IDS else OPTIMIZED_CORPUS),
        "case_id": case_id, "solver": solver, "backend": backend,
        "method": "hybrid", "strategy": strategy, "reverse": reverse,
        "observed_verdict": verdict,
        "solver_invoked": str(getattr(result, "wmc_solver_invoked", None)),
        "wmc_precision_reason": str(getattr(result, "wmc_precision_reason", None)),
        "wmc_print_resolution_distance": str(
            getattr(result, "wmc_print_resolution_distance", None)),
    }
    if case_id in NEGATIVE_CASE_IDS:
        assert verdict == "not_equivalent", (case_id, backend, solver, verdict)
        metadata["verification_status"] = "NEQ_OBSERVED"
    else:
        assert case_id in EQ_CASE_IDS
        assert verdict in {"equivalent", "equivalent*"}, (case_id, backend, solver, verdict)
        metadata["verification_status"] = "EQ_OBSERVED"
    assert result.wmc_solver_invoked is True, (case_id, backend, solver, "WMC not invoked")
    benchmark.extra_info.update(metadata)


# Separate measurement identity; historical node IDs remain available.
if enabled():
    test_versioned_mqt_simulation_solver_inclusive_v1 = test_versioned_mqt_simulation
    del test_versioned_mqt_simulation
