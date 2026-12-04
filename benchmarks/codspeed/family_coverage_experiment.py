"""Experiment only: execute the native verifier through CodSpeed Simulation."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".family-e2e-simulation"
CONFIG = ROOT / "codspeed-family.generated.yml"
BIN = Path(os.getenv("QUPRS_FAMILY_PILOT_BIN", ROOT / "rust/target/release/examples/codspeed_solver_native"))
CASES = (
    ("qwalk-noancilla_3", "wmc_only", "Difference"),
    ("wstate_4", "wmc_only", "Difference"),
    ("qnn_4", "hybrid", "proportional"),
    ("qpeinexact_8", "wmc_only", "Difference"),
)
SOLVERS = ("gpmc", "rawmocs")


def marker(text, solver):
    rows = [line.split() for line in text.splitlines() if line.startswith("NATIVE_VERIFY ")]
    if (len(rows) != 1 or len(rows[0]) != 4 or rows[0][1] != solver
            or rows[0][2] not in {"equivalent", "equivalent*"} or rows[0][3] != "true"):
        raise ValueError(f"Unexpected solver or verdict for {solver}: {rows}")
    return rows[0][2]


def prepare():
    OUT.mkdir()
    manifest = json.loads((ROOT / "docs/development/paper-corpus-manifest.json").read_text())
    fixtures = {row["id"]: row for row in manifest["cohorts"]["table2_mqt"]["cases"]}
    config = ["options:", '  max-time: "5s"', "benchmarks:"]
    rows = {}
    for case, method, strategy in CASES:
        paths, hashes = [], []
        for role in ("source", "transpiled"):
            fixture = fixtures[case][role]
            path = ROOT / fixture["path"]
            data = path.read_bytes()
            if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != fixture["git_blob_sha1"]:
                raise ValueError(f"Input does not match corpus manifest: {path}")
            paths.append(str(path))
            hashes.append(hashlib.sha256(data).hexdigest())
        for solver in SOLVERS:
            label = f"e2e-{case}-{solver}"
            command = [str(BIN), "verify", solver, method, strategy, *paths, "positive"]
            start = time.monotonic()
            native = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=8)
            rows[label] = {"solver": solver, "verdict": marker(native.stdout, solver), "method": method,
                           "strategy": strategy, "input_sha256": hashes, "native_seconds": time.monotonic() - start}
            wrapper = OUT / f"{label}.sh"
            wrapper.write_text("#!/bin/bash\nexec " + shlex.join(command) + " > "
                               + shlex.quote(str(OUT / f"{label}.simulation.stdout")) + "\n")
            wrapper.chmod(0o755)
            config += [f"  - name: {json.dumps('native_family_pilot_v1/' + label)}",
                       f"    exec: {json.dumps('./' + str(wrapper.relative_to(ROOT)))}"]
    CONFIG.write_text("\n".join(config) + "\n")
    (OUT / "evidence.json").write_text(json.dumps({"sha": os.environ["HEAD_SHA"], "cases": rows}, indent=2) + "\n")
    print("FAMILY_NATIVE_PREFLIGHT_PASS", len(rows))


def audit():
    path = OUT / "evidence.json"
    result = json.loads(path.read_text())
    run_id = os.environ["CODSPEED_RUN_ID"]
    expected = {f"e2e-{case}-{solver}" for case, _, _ in CASES for solver in SOLVERS}
    if not run_id or result["sha"] != os.environ["HEAD_SHA"] or set(result["cases"]) != expected:
        raise ValueError("Missing or mismatched Simulation evidence")
    for label, row in result["cases"].items():
        actual = marker((OUT / f"{label}.simulation.stdout").read_text(), row["solver"])
        if actual != row["verdict"]:
            raise ValueError(f"Simulation verdict changed: {label}")
    result["codspeed_run_id"] = run_id
    result["status"] = "SIMULATION_VERDICTS_PASS"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print("FAMILY_SIMULATION_VERDICTS_PASS", len(expected))


if __name__ == "__main__":
    {"prepare": prepare, "audit": audit}[sys.argv[1]]()
