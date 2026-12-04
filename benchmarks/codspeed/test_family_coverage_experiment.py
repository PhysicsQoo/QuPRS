"""Experiment-branch-only four-family native CodSpeed WallTime pilot."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

import pytest

ROOT = Path(os.environ["GITHUB_WORKSPACE"])
BIN = ROOT / "rust/target/release/examples/codspeed_solver_native"
CASES = (
    ("qwalk-noancilla_3", "wmc_only", "Difference"),
    ("wstate_4", "wmc_only", "Difference"),
    ("qnn_4", "hybrid", "proportional"),
    ("qpeinexact_8", "wmc_only", "Difference"),
)
MANIFEST = json.loads((ROOT / "docs/development/paper-corpus-manifest.json").read_text())
FIXTURES = {item["id"]: item for item in MANIFEST["cohorts"]["table2_mqt"]["cases"]}
ARMS = [(case, method, strategy, solver) for case, method, strategy in CASES
        for solver in ("gpmc", "rawmocs")]


def run_native(command):
    start = time.monotonic()
    child = subprocess.Popen(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True)
    timeout = False
    try:
        stdout, stderr = child.communicate(timeout=8)
    except subprocess.TimeoutExpired:
        timeout = True
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = child.communicate()
    return {
        "watchdog_timeout": timeout, "returncode": child.returncode,
        "elapsed_s": time.monotonic() - start,
        "stdout": stdout[-600:], "stderr": stderr[-600:],
    }


@pytest.mark.parametrize(("case", "method", "strategy", "solver"), ARMS,
                         ids=[f"{c}-{m}-{s}" for c, m, _, s in ARMS])
def test_family_pilot(benchmark, case, method, strategy, solver):
    paths = [ROOT / FIXTURES[case][role]["path"] for role in ("source", "transpiled")]
    for role, path in zip(("source", "transpiled"), paths):
        data = path.read_bytes()
        assert hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == (
            FIXTURES[case][role]["git_blob_sha1"]
        )
    result = benchmark(run_native, [str(BIN), "verify", solver, method, strategy,
                                    *map(str, paths), "positive"])
    marks = [s.split() for s in result["stdout"].splitlines() if s.startswith("NATIVE_VERIFY ")]
    passed = (not result["watchdog_timeout"] and result["returncode"] == 0
              and len(marks) == 1 and len(marks[0]) == 4 and marks[0][1] == solver
              and marks[0][2] in ("equivalent", "equivalent*") and marks[0][3] == "true")
    info = dict(case=case, method=method, strategy=strategy, solver=solver,
                source_sha=os.environ["HEAD_SHA"], passed=passed, **result)
    info["source_sha256"] = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
    benchmark.extra_info.update(info)
    with (Path(os.environ["RUNNER_TEMP"]) / "candidate-pilot-science.jsonl").open("a") as f:
        f.write(json.dumps(info, sort_keys=True) + "\n")
    assert passed, info
