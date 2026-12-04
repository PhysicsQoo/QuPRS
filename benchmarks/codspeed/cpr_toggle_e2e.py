"""Generate and audit a bounded four-arm CodSpeed exec-harness pilot."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".cpr-toggle-e2e"
RUNTIME = ROOT / "cpr-runtime"
BIN = RUNTIME / "rust/target/release/examples/cpr_toggle_e2e"
RUNTIME_SHA = "57ea6f5f81deb12ec4fd4ca938894c1405d545b3"
CASES = {
    "qwalk-noancilla_5": ("7d3f1f9703a1548163470c8b2e98456a0aa11eb3", "93ac3681aa2f5bb40f9f85e9bce5da0d479fdd58"),
    "grover-noancilla_6": ("fe7a801a1d2966b6c5a9de509212f95fab1c78fa", "84a0818d78588451514324e1a2eff8250419765a"),
}
OK = {"Equivalent", "EquivalentUpToGlobalPhase"}
CENSORED = {"Timeout", "BuildDeadline"}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    rev = subprocess.check_output(["git", "-C", RUNTIME, "rev-parse", "HEAD"], text=True).strip()
    if rev != RUNTIME_SHA:
        raise ValueError(f"Unexpected CPR runtime revision: {rev}")
    OUT.mkdir()
    config = ["options:", '  max-time: "120s"', "benchmarks:"]
    rows = {}
    for case in ("grover-noancilla_6",):
        hashes = CASES[case]
        family, n = case.rsplit("_", 1)
        filename = f"{family}_nativegates_ibm_qiskit_opt0_{n}.qasm"
        corpus = RUNTIME / "benchmarks/MQTBench"
        paths = [corpus / filename, corpus / "h,ry,rz,cx" / filename]
        for path, expected in zip(paths, hashes):
            data = path.read_bytes()
            if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != expected:
                raise ValueError(f"Unexpected circuit bytes: {path}")
        for arm in ("off", "on"):
            label = f"{case}-cpr-{arm}"
            wrapper = OUT / f"{label}.sh"
            output = OUT / f"{label}.stdout"
            command = shlex.join([str(BIN), arm, *map(str, paths)])
            wrapper.write_text(f"#!/bin/bash\nexec {command} > {shlex.quote(str(output))}\n")
            wrapper.chmod(0o755)
            config += [f"  - name: {json.dumps('cpr_toggle_e2e_v1/' + label)}",
                       f"    exec: {json.dumps('./' + str(wrapper.relative_to(ROOT)))}"]
            rows[label] = {"arm": arm, "case": case, "input_git_blobs": hashes}
    (ROOT / "codspeed-cpr-toggle.generated.yml").write_text("\n".join(config) + "\n")
    (OUT / "evidence.json").write_text(json.dumps({
        "driver_sha": os.environ["HEAD_SHA"], "runtime_sha": rev, "binary_sha256": sha256(BIN),
        "gpmc_sha256": sha256(Path(os.environ["QUPRS_GPMC_PATH"])), "arms": rows,
    }, indent=2) + "\n")


def audit():
    path = OUT / "evidence.json"
    doc = json.loads(path.read_text())
    doc["codspeed_run_id"] = os.getenv("CODSPEED_RUN_ID", "")
    issues = []
    for label, row in doc["arms"].items():
        output = OUT / f"{label}.stdout"
        if not output.exists():
            issues.append(f"{label}: missing output")
            continue
        records = [l.split() for l in output.read_text().splitlines() if l.startswith("CPR_E2E ")]
        if len(records) != 1 or len(records[0]) < 4 or records[0][1] != row["arm"]:
            issues.append(f"{label}: invalid output")
            continue
        status, invoked = records[0][2:4]
        row.update(status=status, solver_invoked=invoked, stage_diagnostic=records[0][4:])
        if status not in OK | CENSORED or invoked not in {"true", "false"}:
            issues.append(f"{label}: {status}/{invoked}")
    doc["issues"] = issues
    path.write_text(json.dumps(doc, indent=2) + "\n")
    if not doc["codspeed_run_id"] or issues:
        raise ValueError(f"Simulation evidence incomplete: {issues}")


if __name__ == "__main__":
    {"prepare": prepare, "audit": audit}[sys.argv[1]]()
