"""Opt-in exact-HEAD E2E candidate Simulation, separate from legacy IDs."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from benchmarks.codspeed.curated_qualification import OPTIONS, SUITE, route
from benchmarks.codspeed.curated_plan import build_plan
from benchmarks.codspeed.suite_compat import candidate_source_hashes, load_catalog

RECEIPT = os.environ.get("QUPRS_CURATED_QUALIFICATION_RECEIPT")
if not RECEIPT:
    pytest.skip("Explicit qualified candidate receipt required", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SUITE_SPEC = next(s for s in load_catalog()["suites"] if s["suite_id"] == SUITE)
CASES = {c["id"]: c for c in SUITE_SPEC["candidates"]}
RECEIPT_BYTES = Path(RECEIPT).read_bytes()
RECEIPT_SHA256 = hashlib.sha256(RECEIPT_BYTES).hexdigest()
DOC = json.loads(RECEIPT_BYTES)
HEAD = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
TREE = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], text=True).strip()
BACKEND = os.environ["QUPRS_CURATED_BACKEND"]
if HEAD != os.environ["HEAD_SHA"]:
    raise ValueError("benchmark checkout is not requested HEAD")
PLAN = build_plan(DOC, SUITE_SPEC, candidate_source_hashes(SUITE_SPEC, ROOT),
                  sha=HEAD, tree=TREE, backend=BACKEND)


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
    metadata = dict(arm, **observed, suite_id=SUITE, source_sha=HEAD,
                    qualification_receipt_sha256=RECEIPT_SHA256,
                    measurement_scope="verification_cpu_subprocess_included",
                    performance_certified=False)
    codspeed_benchmark.extra_info.update(metadata)
