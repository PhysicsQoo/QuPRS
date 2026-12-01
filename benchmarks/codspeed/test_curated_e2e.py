"""Opt-in same-run curated E2E Simulation for both Python API backends."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from benchmarks.codspeed.curated_qualification import OPTIONS, SUITE, route
from benchmarks.codspeed.curated_export import BACKENDS, load_plans, uri
from benchmarks.codspeed.suite_compat import candidate_source_hashes, load_catalog

EVIDENCE = os.environ.get("QUPRS_CURATED_EVIDENCE_DIR")
if not EVIDENCE:
    pytest.skip("Explicit qualified candidate receipts required", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SUITE_SPEC = next(s for s in load_catalog()["suites"] if s["suite_id"] == SUITE)
CASES = {c["id"]: c for c in SUITE_SPEC["candidates"]}
HEAD = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
TREE = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], text=True).strip()
if HEAD != os.environ["HEAD_SHA"]:
    raise ValueError("benchmark checkout is not requested HEAD")
PLANS, RECEIPT_HASHES = load_plans(EVIDENCE, SUITE_SPEC,
    candidate_source_hashes(SUITE_SPEC, ROOT), head=HEAD, tree=TREE)
PLAN = [arm for backend in BACKENDS for arm in PLANS[backend]]


@pytest.mark.parametrize("arm", PLAN, ids=[
    f"{a['case_id']}-{a['backend']}-{a['solver']}-curated-e2e-v1" for a in PLAN
])
def test_curated_e2e_simulation(codspeed_benchmark, arm):
    if not os.environ.get("CODSPEED_ENV"):
        pytest.skip("Candidate measurement requires the CodSpeed instrument")
    from QuPRS import check_equivalence

    paths = [ROOT / p for p in CASES[arm["case_id"]]["pair_paths"]]
    source = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
    assert source == arm["source_sha256"]
    result = codspeed_benchmark(
        check_equivalence, *(str(p) for p in paths), backend=arm["backend"],
        tool_name=arm["solver"], method=arm["method"], strategy=arm["strategy"],
        timeout=arm["timeout"], **OPTIONS,
    )
    observed = dict(solver_invoked=result.wmc_solver_invoked,
                    precision_reason=getattr(result, "wmc_precision_reason", None))
    assert result.tool_name == arm["solver"]
    assert str(result.equivalent) == arm["verdict"]
    assert route(observed) == arm["route"]
    metadata = dict(arm, **observed, uri=uri(arm), suite_id=SUITE, source_sha=HEAD,
                    qualification_receipt_sha256=RECEIPT_HASHES[arm["backend"]],
                    observed_verdict=str(result.equivalent), observed_route=route(observed),
                    measurement_scope="verification_cpu_subprocess_included",
                    performance_certified=False)
    codspeed_benchmark.extra_info.update(metadata)
    # Outside the instrumented call. Do not reconstruct the original export.
    with (Path(EVIDENCE) / "outcomes.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(metadata, sort_keys=True, allow_nan=False) + "\n")
