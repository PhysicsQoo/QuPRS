"""Bounded, best-effort retrieval of historical scheduling hints, not evidence.

Freeze one snapshot before the matrix starts. Only completed successful
runs and digest-verified audit ZIPs are eligible. On unavailable/expired
history, fall back to the historical seed without failing measurement.
"""
from __future__ import annotations
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlencode
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.codspeed.ci_shard_plan import MAX_HISTORY, validate_history

MAX_BYTES = 1_000_000


def history_row(run, artifact, data):
    if (run["status"] != "completed" or run["conclusion"] != "success"
            or artifact["expired"] or artifact["size_in_bytes"] != len(data)
            or not 0 < len(data) <= MAX_BYTES
            or artifact["name"] != f"quprs-cross-instrument-audit-attempt-{run['run_attempt']}"
            or artifact["workflow_run"]["id"] != run["id"]
            or artifact["workflow_run"]["head_sha"] != run["head_sha"]
            or artifact["digest"] != "sha256:" + hashlib.sha256(data).hexdigest()):
        raise ValueError("Historical audit artifact identity mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        matches = [m for m in z.infolist() if m.filename == "cross-instrument-report.json"]
        if len(matches) != 1 or not 0 < matches[0].file_size <= MAX_BYTES:
            raise ValueError("Missing or oversized scheduling audit report")
        report = json.loads(z.read(matches[0]))
    plan = report["ci_shard_plan"]
    weights = plan["case_cost_us"]
    uris = report["simulation_uris"]
    if (report["schema"] != "quprs-codspeed-cross-instrument-v2"
            or report["head_sha"] != run["head_sha"]
            or report["simulation_scope"] != "verification_cpu_subprocess_included"
            or report["evidence_collection"] != "COMPLETE"
            or plan["schema"] != "quprs-ci-shard-plan-v1"
            or len(uris) != len(set(uris)) or set(uris) != set(weights)
            or set(plan["baseline_assignment"]) != set(weights)
            or plan["case_count"] != len(weights)):
        raise ValueError("Historical audit report not eligible for scheduling")
    row = {"run_id": run["id"], "head_sha": run["head_sha"], "artifact_id": artifact["id"],
           "zip_sha256": artifact["digest"][7:], "weights": weights}
    validate_history([row])
    return row


def fetch_history(repo, current, branch, *, budget=12):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid repository")
    deadline = time.monotonic() + budget
    result, seen = [], set()

    def get(path, *, binary=False):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Scheduling history budget exhausted")
        output = subprocess.check_output(["gh", "api", "--method", "GET", path],
                                         timeout=min(4, remaining), stderr=subprocess.DEVNULL)
        if len(output) > MAX_BYTES:
            raise ValueError("Oversized scheduling history response")
        return output if binary else json.loads(output)

    for ref in dict.fromkeys([branch, "dev"]):
        if not ref or len(result) >= MAX_HISTORY or time.monotonic() >= deadline:
            break
        try:
            query = urlencode({"branch": ref, "status": "success", "per_page": 8})
            runs = get(f"repos/{repo}/actions/workflows/codspeed.yml/runs?{query}")["workflow_runs"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            continue
        for run in runs:
            if len(result) >= MAX_HISTORY or time.monotonic() >= deadline:
                break
            try:
                if (run["id"] >= current or run["id"] in seen or
                        run["head_repository"]["full_name"] != repo):
                    continue
                seen.add(run["id"])
                rows = get(f"repos/{repo}/actions/runs/{run['id']}/artifacts?per_page=100")["artifacts"]
                name = f"quprs-cross-instrument-audit-attempt-{run['run_attempt']}"
                matches = [a for a in rows if a["name"] == name and not a["expired"]]
                if len(matches) != 1 or not 0 < matches[0]["size_in_bytes"] <= MAX_BYTES:
                    continue
                artifact = matches[0]
                data = get(f"repos/{repo}/actions/artifacts/{artifact['id']}/zip", binary=True)
                result.append(history_row(run, artifact, data))
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile):
                # History is optional; none of these bytes can certify current CI.
                continue
    return validate_history(result)


def main():
    try:
        history = fetch_history(os.environ["GITHUB_REPOSITORY"], int(os.environ["GITHUB_RUN_ID"]),
                                os.environ.get("GITHUB_HEAD_REF") or os.environ.get("GITHUB_REF_NAME", ""))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        history = []
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as stream:
        stream.write("history=" + json.dumps(history, separators=(",", ":")) + "\n")
    print("ADAPTIVE_SHARD_HISTORY", [row["run_id"] for row in history])


if __name__ == "__main__":
    main()
