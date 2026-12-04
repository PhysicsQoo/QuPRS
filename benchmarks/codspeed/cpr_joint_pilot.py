"""Bounded external-case CPR E2E Simulation, not a production router."""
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
INPUTS = ROOT / "benchmarks/codspeed/cpr_external_inputs"
ORACLE_SHA = {
    "synthetic-oracle.json": "2315e05847699e47ae0ed7787339691a7d6149d9be037ecefff7c87e0695c94a",
    "methane-oracle.json": "aab41acd09a1b5a5fc1bebf2d6870baec335353f5927cb71ef356465565524c3",
}
# Balance the expensive cases across four independent jobs. Both algorithms,
# both expected verdicts, and both solvers for each case stay on the same runner.
SHARDS = (
    ("walsh-4", "walsh-17", "dense-xor-14"),
    ("walsh-11", "walsh-16", "xor-and-3"),
    ("walsh_pi4-17", "xor-and-6", "dense-xor-15"),
    ("methane", "xor-and-8", "dense-xor-10"),
)
ARMS = ("ordinary", "selective")
SOLVERS = ("gpmc", "rawmocs")
EQ = {"Equivalent", "EquivalentUpToGlobalPhase"}
NEQ = {"NotEquivalent"}
CENSOR = {"OuterWatchdog", "Timeout", "BuildDeadline", "ResourceLimit"}
BUDGET = 12

RISK = re.compile(r"^RISK n=(\d+) max_order=(\d+) subset_visits_at_least=(\d+)$", re.M)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen_hashes():
    for name, sha in ORACLE_SHA.items():
        if digest(INPUTS / name) != sha:
            raise ValueError(f"Oracle byte mismatch: {name}")
    synthetic = json.loads((INPUTS / "synthetic-oracle.json").read_text())
    methane = json.loads((INPUTS / "methane-oracle.json").read_text())
    hashes = {k: v for row in synthetic for k, v in row["files"].items()}
    hashes.update(methane["hashes"])
    if len(hashes) != 36 or set(hashes) != {p.name for p in INPUTS.glob("*.qasm")}:
        raise ValueError("Expected the original 36 oracle-bound QASM files")
    for name, sha in hashes.items():
        if digest(INPUTS / name) != sha:
            raise ValueError(f"Frozen input byte mismatch: {name}")
    return hashes


def fixtures(case, expected):
    suffix = "perturb" if expected == "NEQ" else "reordered" if case == "methane" else "rewrite"
    return [INPUTS / f"{case}-{suffix_}.qasm" for suffix_ in ("original", suffix)]


def label(case, expected, solver, arm):
    return f"e2e-{case}-{expected.lower()}-{solver}-{arm}"


def prepare():
    shard = int(os.environ["CPR_EXTERNAL_SHARD"])
    if not 0 <= shard < len(SHARDS):
        raise ValueError("Invalid external cohort shard")
    hashes = frozen_hashes()
    OUT.mkdir()
    config = ["options:", '  max-time: "18s"', "benchmarks:"]
    rows = {}
    for case in SHARDS[shard]:
        for expected in ("EQ", "NEQ"):
            paths = fixtures(case, expected)
            for solver in SOLVERS:
                for arm in ARMS:
                    key = label(case, expected, solver, arm)
                    command = shlex.join([sys.executable, str(Path(__file__).resolve()),
                                          "run", case, expected, solver, arm])
                    wrapper = OUT / f"{key}.sh"
                    wrapper.write_text(f"#!/bin/bash\nexec {command}\n")
                    wrapper.chmod(0o755)
                    config += [f"  - name: {json.dumps('cpr_external_v1/' + key)}",
                               f"    exec: {json.dumps('./' + str(wrapper.relative_to(ROOT)))}"]
                    rows[key] = dict(case=case, expected=expected, solver=solver, arm=arm,
                                     input_sha256=[hashes[p.name] for p in paths])
    CONFIG.write_text("\n".join(config) + "\n")
    (OUT / "evidence.json").write_text(json.dumps({
        "sha": os.environ["HEAD_SHA"], "shard": shard, "cases": rows, "oracles": ORACLE_SHA,
        "common_outer_wall_budget_s": BUDGET, "binary_sha256": digest(BIN),
        "gpmc_sha256": digest(Path(os.environ["QUPRS_GPMC_PATH"])),
    }, indent=2) + "\n")


def attempt(mode, solver, paths, end, switch=False):
    remain = end - time.monotonic()
    if remain < 1:
        return {"status": "OuterWatchdog", "stage": mode, "risk": None}
    env = dict(os.environ)
    env.pop("CPR_PROBE_SWITCH", None)
    if switch:
        env["CPR_PROBE_SWITCH"] = "1"
    p = subprocess.Popen([str(BIN), mode, solver, *map(str, paths), str(int(remain))],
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
        if "experimental CPR: BuildDeadline" in stderr:
            row["status"] = "BuildDeadline"
        elif "RESOURCE_LIMIT:" in stderr:
            row["status"] = "ResourceLimit"
        else:
            row["status"] = "Error"
    else:
        match = re.search(r"^status=(\w+) solver=(true|false)", stdout, re.M)
        row["status"] = match[1] if match else "Error"
        if match:
            row["solver_invoked"] = match[2] == "true"
    return row


def run(case, expected, solver, arm):
    if arm not in ARMS or solver not in SOLVERS or expected not in {"EQ", "NEQ"}:
        raise ValueError((case, expected, solver, arm))
    paths = fixtures(case, expected)
    end = time.monotonic() + BUDGET
    first = attempt("off", solver, paths, end, arm == "selective")
    fallback = attempt("on", solver, paths, end) if first["status"] == "Switch" else None
    result = dict(case=case, expected=expected, solver=solver, arm=arm, first=first, fallback=fallback)
    path = OUT / f"{label(case, expected, solver, arm)}.simulation.stdout"
    # Warmups/repetitions must not overwrite an earlier wrong or censored outcome.
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(result) + "\n")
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
        expected_verdicts = EQ if row["expected"] == "EQ" else NEQ
        statuses = set()
        observed = []
        for line in source.read_text().splitlines() if source.exists() else ():
            actual = json.loads(line)
            if any(actual[field] != row[field] for field in ("case", "expected", "solver", "arm")):
                issues.append(f"{key}: mismatched input identity")
                continue
            first, fallback = actual["first"], actual["fallback"]
            final = (fallback or first)["status"]
            statuses.add(final)
            observed.append(actual)
            if final not in expected_verdicts | CENSOR:
                issues.append(f"{key}: wrong verdict or unexpected error: {final}")
            if bool(fallback) != (row["arm"] == "selective" and first["status"] == "Switch"):
                issues.append(f"{key}: malformed CPR switch")
        if not observed:
            issues.append(f"{key}: missing observed output")
        row.update(observed=observed, statuses=sorted(statuses),
                   all_observed_correct=bool(statuses) and statuses <= expected_verdicts)
    result.update(codspeed_run_id=run_id, issues=issues,
                  status="SIMULATION_RECEIPTS_VERIFIED" if not issues else "SIMULATION_INCOMPLETE")
    path.write_text(json.dumps(result, indent=2) + "\n")
    if issues:
        raise ValueError("; ".join(issues))


if __name__ == "__main__":
    {"prepare": prepare, "audit": audit, "run": run}[sys.argv[1]](*sys.argv[2:])
