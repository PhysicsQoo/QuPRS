"""Experiment only: matched CPR and native solver E2E Simulation."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".cpr-joint-e2e"
CONFIG = ROOT / "codspeed-cpr-joint.generated.yml"
BIN = Path(os.getenv("QUPRS_FAMILY_PILOT_BIN", ROOT / "rust/target/release/examples/cpr_joint_pilot"))
EXPECTED = {"qwalk-noancilla_3": "Equivalent", "wstate_4": "EquivalentUpToGlobalPhase"}
CASES = tuple((case, arm) for case in EXPECTED for arm in ("off", "on"))
SOLVERS = ("gpmc", "rawmocs")


def marker(text, solver, arm, expected):
    rows = [line.split() for line in text.splitlines() if line.startswith("CPR_JOINT ")]
    if (len(rows) != 1 or len(rows[0]) != 5 or rows[0][1:3] != [arm, solver]
            or rows[0][3] != expected or rows[0][4] != "true"):
        raise ValueError(f"Unexpected solver or verdict for {solver}: {rows}")
    return rows[0][3]


def prepare():
    OUT.mkdir()
    manifest = json.loads((ROOT / "docs/development/paper-corpus-manifest.json").read_text())
    fixtures = {row["id"]: row for row in manifest["cohorts"]["table2_mqt"]["cases"]}
    config = ["options:", '  max-time: "5s"', "benchmarks:"]
    rows = {}
    for case, arm in CASES:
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
            label = f"e2e-{case}-{arm}-{solver}"
            command = [str(BIN), arm, solver, *paths]
            start = time.monotonic()
            native = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=8)
            rows[label] = {"case": case, "solver": solver, "verdict": marker(native.stdout, solver, arm, EXPECTED[case]), "arm": arm, "input_sha256": hashes, "native_seconds": time.monotonic() - start}
            wrapper = OUT / f"{label}.sh"
            wrapper.write_text("#!/bin/bash\nexec " + shlex.join(command) + " > "
                               + shlex.quote(str(OUT / f"{label}.simulation.stdout")) + "\n")
            wrapper.chmod(0o755)
            config += [f"  - name: {json.dumps('cpr_joint_zero_rr_v1/' + label)}",
                       f"    exec: {json.dumps('./' + str(wrapper.relative_to(ROOT)))}"]
    CONFIG.write_text("\n".join(config) + "\n")
    (OUT / "evidence.json").write_text(json.dumps({"sha": os.environ["HEAD_SHA"], "cases": rows}, indent=2) + "\n")
    print("FAMILY_NATIVE_PREFLIGHT_PASS", len(rows))


def audit():
    path = OUT / "evidence.json"
    result = json.loads(path.read_text())
    run_id = os.environ["CODSPEED_RUN_ID"]
    expected = {f"e2e-{case}-{arm}-{solver}" for case, arm in CASES for solver in SOLVERS}
    if not run_id or result["sha"] != os.environ["HEAD_SHA"] or set(result["cases"]) != expected:
        raise ValueError("Missing or mismatched Simulation evidence")
    for label, row in result["cases"].items():
        actual = marker((OUT / f"{label}.simulation.stdout").read_text(), row["solver"], row["arm"], EXPECTED[row["case"]])
        if actual != row["verdict"]:
            raise ValueError(f"Simulation verdict changed: {label}")
    result["codspeed_run_id"] = run_id
    result["status"] = "SIMULATION_VERDICTS_PASS"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print("FAMILY_SIMULATION_VERDICTS_PASS", len(expected))


if __name__ == "__main__":
    {"prepare": prepare, "audit": audit}[sys.argv[1]]()
