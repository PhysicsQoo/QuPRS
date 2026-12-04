"""One-shot CPR selective-trigger E2E Simulation, not a production router."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".cpr-joint-e2e"
CONFIG = ROOT / "codspeed-cpr-joint.generated.yml"
BIN = Path(os.getenv("QUPRS_FAMILY_PILOT_BIN", ROOT / "rust/target/release/examples/cpr_joint_pilot"))
CASES = {
    "qwalk-noancilla_5": ("91615d04fd301e581bdd5631adfc4378ecc5bdb88c49e4018a35c70e5ba43c91",
                         "68fa35d2dd38faf811ac6e8b1fa9e8f57c0949f2a6bb261ee9374bf7243f3bb3"),
    "grover-noancilla_6": ("eaaeb3dd38e0f9020b38bcfc9d3987d48f564728d370d18b3afe11b2ecd044a7",
                         "ef651fc88ce87ae417a7f84e3af600f09cdcf0fad80abbeb04d613964d08d361"),
}
ARMS = ("ordinary", "selective")
BUDGET = 30
SUCCESS = {"Equivalent", "EquivalentUpToGlobalPhase"}
CENSOR = {"OuterWatchdog", "Timeout", "BuildDeadline"}
RISK = re.compile(r"^RISK n=(\d+) max_order=(\d+) subset_visits_at_least=(\d+)$", re.M)


def fixtures(case):
    family, size = case.rsplit("_", 1)
    name = f"{family}_nativegates_ibm_qiskit_opt0_{size}.qasm"
    corpus = ROOT / "benchmarks/MQTBench"
    paths = [corpus / name, corpus / "h,ry,rz,cx" / name]
    if tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths) != CASES[case]:
        raise ValueError(f"Input bytes do not match the frozen witness for {case}")
    return paths


def label(case, arm):
    return f"e2e-{case}-{arm}-gpmc"


def prepare():
    OUT.mkdir()
    config = ["options:", '  max-time: "45s"', "benchmarks:"]
    rows = {}
    for case in CASES:
        fixtures(case)
        for arm in ARMS:
            key = label(case, arm)
            command = shlex.join([sys.executable, str(Path(__file__).resolve()), "run", case, arm])
            wrapper = OUT / f"{key}.sh"
            wrapper.write_text(f"#!/bin/bash\nexec {command}\n")
            wrapper.chmod(0o755)
            config += [f"  - name: {json.dumps('cpr_selective_v1/' + key)}",
                       f"    exec: {json.dumps('./' + str(wrapper.relative_to(ROOT)))}"]
            rows[key] = {"case": case, "arm": arm, "input_sha256": CASES[case]}
    CONFIG.write_text("\n".join(config) + "\n")
    (OUT / "evidence.json").write_text(json.dumps({
        "sha": os.environ["HEAD_SHA"], "cases": rows, "common_outer_wall_budget_s": BUDGET,
        "binary_sha256": hashlib.sha256(BIN.read_bytes()).hexdigest(),
        "gpmc_sha256": hashlib.sha256(Path(os.environ["QUPRS_GPMC_PATH"]).read_bytes()).hexdigest(),
    }, indent=2) + "\n")


def attempt(mode, paths, end, switch=False):
    remain = end - time.monotonic()
    if remain < 1:
        return {"status": "OuterWatchdog", "stage": mode, "risk": None}
    env = dict(os.environ)
    env.pop("CPR_PROBE_SWITCH", None)
    if switch:
        env["CPR_PROBE_SWITCH"] = "1"
    p = subprocess.Popen([str(BIN), mode, "gpmc", *map(str, paths), str(int(remain))],
                         env=env, start_new_session=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    stopped = False
    try:
        stdout, stderr = p.communicate(timeout=max(0, end - time.monotonic()))
    except subprocess.TimeoutExpired:
        stopped = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = p.communicate(timeout=3)
    risk = RISK.search(stderr)
    row = dict(stage=mode, risk=list(map(int, risk.groups())) if risk else None,
               exit_code=p.returncode, stdout=stdout[-3000:], stderr=stderr[-3000:])
    if stopped:
        row["status"] = "OuterWatchdog"
    elif p.returncode == 77 and switch and risk:
        row["status"] = "Switch"
    elif p.returncode != 0:
        row["status"] = "BuildDeadline" if "experimental CPR: BuildDeadline" in stderr else "Error"
    else:
        match = re.search(r"^status=(\w+) solver=(true|false)", stdout, re.M)
        row["status"] = match[1] if match else "Error"
        if match:
            row["solver_invoked"] = match[2] == "true"
    return row


def run(case, arm):
    if arm not in ARMS:
        raise ValueError(arm)
    paths = fixtures(case)
    end = time.monotonic() + BUDGET
    first = attempt("off", paths, end, arm == "selective")
    fallback = attempt("on", paths, end) if first["status"] == "Switch" else None
    result = {"case": case, "arm": arm, "first": first, "fallback": fallback}
    path = OUT / f"{label(case, arm)}.simulation.stdout"
    path.write_text(json.dumps(result) + "\n")
    print(json.dumps(result))


def audit():
    path = OUT / "evidence.json"
    result = json.loads(path.read_text())
    run_id = os.environ.get("CODSPEED_RUN_ID")
    if not run_id or result["sha"] != os.environ["HEAD_SHA"]:
        raise ValueError("Missing or mismatched Simulation evidence")
    issues = []
    for key, row in result["cases"].items():
        source = OUT / f"{key}.simulation.stdout"
        if not source.is_file():
            issues.append(f"{key}: missing observed output")
            continue
        actual = json.loads(source.read_text())
        if actual["case"] != row["case"] or actual["arm"] != row["arm"]:
            issues.append(f"{key}: mismatched input identity")
            continue
        first, fallback = actual["first"], actual["fallback"]
        final = fallback or first
        if final["status"] not in SUCCESS | CENSOR:
            issues.append(f"{key}: invalid outcome {final['status']}")
        if row["arm"] == "selective" and not fallback:
            issues.append(f"{key}: switch not observed")
        if row["arm"] == "ordinary" and fallback:
            issues.append(f"{key}: baseline must not switch")
        row.update(first=first, fallback=fallback, final_status=final["status"])
    result.update(codspeed_run_id=run_id, issues=issues,
                  status="SIMULATION_RECEIPTS_VERIFIED" if not issues else "SIMULATION_INCOMPLETE")
    path.write_text(json.dumps(result, indent=2) + "\n")
    if issues:
        raise ValueError("; ".join(issues))


if __name__ == "__main__":
    {"prepare": prepare, "audit": audit, "run": run}[sys.argv[1]](*sys.argv[2:])
