"""Read-only exact-attempt acquisition; a trusted caller supplies policy, not a PR.

The GitHub API and reviewed producer workflow are trust boundaries. Upload logs
are corroborating provenance, not cryptographic attestations or authorization.
"""
import argparse
import re
import subprocess
from datetime import datetime
from pathlib import Path

from release_collect import checked_zip
from release_evidence import canonical, digest, load, require, sha


def positive(value):
    return type(value) is int and value > 0


def validate_policy(p):
    require(set(p) == {"repository", "repository_id", "run_id", "run_attempt", "workflow_id",
                       "workflow_path", "event", "head_sha", "required_jobs", "artifacts"}, "policy fields")
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", p["repository"])
            and all(n not in (".", "..") for n in p["repository"].split("/")), "repository")
    require(all(positive(p[k]) for k in ("repository_id", "run_id", "run_attempt", "workflow_id")), "IDs")
    require(re.fullmatch(r"[0-9a-f]{40}", p["head_sha"]), "head SHA")
    require(p["workflow_path"].startswith(".github/workflows/") and p["event"], "workflow policy")
    jobs = p["required_jobs"]
    require(isinstance(jobs, list) and jobs and all(isinstance(n, str) and n for n in jobs)
            and len(set(jobs)) == len(jobs), "required jobs")
    rows = p["artifacts"]
    require(isinstance(rows, list) and rows, "artifact inventory")
    for a in rows:
        require(set(a) == {"id", "name", "zip_sha256", "job", "upload_step"}, "artifact fields")
        require(positive(a["id"]) and digest(a["zip_sha256"]) and isinstance(a["name"], str)
                and a["name"] and a["job"] in jobs and isinstance(a["upload_step"], str)
                and a["upload_step"], "artifact policy")
    require(len({a["id"] for a in rows}) == len(rows) == len({a["name"] for a in rows}), "duplicate artifact policy")


class GitHubReadOnly:
    """Use gh authentication; no mutation, credential forwarding, or URL caching."""
    def get(self, endpoint, output=None):
        cmd = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
        if output is None:
            return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=300, check=True).stdout
        with output.open("xb") as stream:
            subprocess.run(cmd, stdout=stream, stderr=subprocess.PIPE, timeout=300, check=True)

    def json(self, endpoint):
        return load(self.get(endpoint))


def attempt_jobs(api, endpoint):
    rows, total = [], None
    for page in range(1, 1001):
        result = api.json(f"{endpoint}/jobs?per_page=100&page={page}")
        if total is None:
            total = result["total_count"]
        batch = result["jobs"]
        require(type(total) is int and total >= 0 and result["total_count"] == total
                and isinstance(batch, list) and len(batch) <= 100, "job pagination")
        rows.extend(batch)
        require(len(rows) <= total, "job inventory overflow")
        if len(rows) == total:
            require(len({j["id"] for j in rows}) == total, "duplicate job ID")
            return rows
        require(len(batch) == 100, "incomplete job inventory")
    raise ValueError("job pagination limit")


def upload_receipt(log, artifact):
    """Corroborate the exact ID/name/digest in a single upload transaction."""
    pending, matches = None, []
    for line in log.decode("utf-8", errors="replace").splitlines():
        line = re.sub(r"\x1b\[[0-9;]*m", "", line)
        m = re.search(r"SHA256 digest of uploaded artifact zip is ([0-9a-f]{64})\s*$", line)
        if m:
            pending = m[1]
        m = re.search(r"Artifact (.+)\.zip successfully finalized\. Artifact ID(?: is)? ([0-9]+)\s*$", line)
        if m:
            if int(m[2]) == artifact["id"] or m[1] == artifact["name"]:
                matches.append((m[1], int(m[2]), pending))
            pending = None
    require(matches == [(artifact["name"], artifact["id"], artifact["zip_sha256"])], "upload receipt mismatch")


def timestamp(value):
    require(isinstance(value, str) and value.endswith("Z"), "execution timestamp")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def job_interval(policy, job, number):
    require(positive(job["id"]) and job["run_id"] == policy["run_id"]
            and job["run_attempt"] == number and job["head_sha"] == policy["head_sha"]
            and job["status"] == "completed", "job identity: " + job["name"])
    start, end = timestamp(job["started_at"]), timestamp(job["completed_at"])
    require(start <= end, "invalid execution interval: " + job["name"])
    return start, end


def deferred_wheel_smoke(policy, name, rows, number):
    """Allow only the reviewed Release-Ready wheel matrix's unexpanded skip."""
    if (policy["repository"], policy["workflow_path"]) != (
            "PhysicsQoo/QuPRS", ".github/workflows/release-ready-main.yml"):
        return None
    match = re.fullmatch(
        r"Installed artifacts / Platform wheels \((ubuntu-latest|ubuntu-24\.04-arm|macos-15-intel|macos-15)\) / Wheel smoke \(\1, py3\.(11|12|13|14)\)", name)
    if not match:
        return None
    os = match[1]
    prefix = f"Installed artifacts / Platform wheels ({os}) / "
    builder = prefix + "Build wheels on " + os
    siblings = {prefix + f"Wheel smoke ({os}, py3.{py})" for py in (11, 12, 13, 14)}
    require(siblings | {builder} <= set(policy["required_jobs"]), "deferred matrix policy incomplete")
    require(not any(j["name"] in siblings for j in rows), "partially expanded wheel matrix")
    placeholders = [j for j in rows if j["name"] == prefix +
                    "Wheel smoke (${{ inputs.os }}, py${{ matrix.python-version }})"]
    builders = [j for j in rows if j["name"] == builder]
    require(len(placeholders) == len(builders) == 1, "missing or ambiguous deferred matrix witness")
    placeholder, prerequisite = placeholders[0], builders[0]
    start, end = job_interval(policy, placeholder, number)
    _, builder_end = job_interval(policy, prerequisite, number)
    require(placeholder["conclusion"] == "skipped" and placeholder["steps"] == []
            and prerequisite["conclusion"] == "failure" and builder_end <= start
            and placeholder["id"] != prerequisite["id"], "invalid deferred matrix witness")
    return end, placeholder["id"], builder


def select_jobs(policy, attempts):
    """Same execution-interval rule as codspeed-attempt-evidence.cjs."""
    require(len(attempts) == policy["run_attempt"], "incomplete attempt inventory")
    selected = {}
    for name in policy["required_jobs"]:
        prior = None
        deferred_end = None
        deferred_builder = None
        seen = set()
        for number, rows in enumerate(attempts, 1):
            matches = [j for j in rows if j["name"] == name]
            if not matches and prior is None and number < policy["run_attempt"]:
                deferred = deferred_wheel_smoke(policy, name, rows, number)
                if deferred is not None:
                    skipped_end, placeholder_id, deferred_builder = deferred
                    require(deferred_end is None or skipped_end >= deferred_end,
                            "deferred matrix interval drift: " + name)
                    deferred_end = skipped_end
                    seen.add(placeholder_id)
                    continue
            require(len(matches) == 1, "missing or ambiguous job: " + name)
            j = matches[0]
            start, end = job_interval(policy, j, number)
            if prior is None and deferred_end is not None:
                require(start > deferred_end and j["id"] not in seen,
                        "deferred matrix execution overlap or reused placeholder ID: " + name)
                prefix = name.split(" / Wheel smoke (", 1)[0] + " / "
                require(not any(row["name"] == prefix +
                                "Wheel smoke (${{ inputs.os }}, py${{ matrix.python-version }})" for row in rows),
                        "expanded and unexpanded matrix coexist")
                builders = [row for row in rows if row["name"] == deferred_builder]
                require(len(builders) == 1, "missing or ambiguous recovered matrix prerequisite")
                _, builder_end = job_interval(policy, builders[0], number)
                require(builders[0]["conclusion"] == "success" and builder_end <= start,
                        "recovered matrix prerequisite not successful: " + name)
            if prior:
                old_start, old_end = timestamp(prior["started_at"]), timestamp(prior["completed_at"])
                if (start, end) == (old_start, old_end):
                    require(j["conclusion"] == prior["conclusion"], "carried conclusion changed: " + name)
                    seen.add(j["id"])
                    continue
                require(start > old_end and j["id"] not in seen, "ambiguous rerun: " + name)
            prior = j
            seen.add(j["id"])
        require(prior is not None and prior["conclusion"] == "success", "latest producer not successful: " + name)
        selected[name] = prior
    return selected


def run_identity(run, p, attempt, final):
    require(run["id"] == p["run_id"] and run["run_attempt"] == attempt
            and run["workflow_id"] == p["workflow_id"] and run["event"] == p["event"]
            and run["head_sha"] == p["head_sha"] and run["path"] == p["workflow_path"]
            and run["status"] == "completed", "run identity")
    if final:
        require(run["conclusion"] == "success", "final attempt not successful")
    for k in ("repository", "head_repository"):
        require(run[k]["id"] == p["repository_id"] and run[k]["full_name"] == p["repository"], "run repository")


def collect(api, policy, output):
    validate_policy(policy)
    p = policy
    base = f"repos/{p['repository']}/actions"
    root = f"{base}/runs/{p['run_id']}"
    run = api.json(root)
    run_identity(run, p, p["run_attempt"], True)
    attempts = []
    for number in range(1, p["run_attempt"] + 1):
        endpoint = f"{root}/attempts/{number}"
        run_identity(api.json(endpoint), p, number, number == p["run_attempt"])
        attempts.append(attempt_jobs(api, endpoint))
    jobs = select_jobs(p, attempts)
    # No overwrite or receipt on failure. An incomplete directory is not admissible.
    output.mkdir(parents=True, exist_ok=False)
    selected, logs = [], {}
    producer = {"head_sha": p["head_sha"], "path": p["workflow_path"], "repository_id": p["repository_id"]}
    for a in p["artifacts"]:
        job = jobs[a["job"]]
        steps = [s for s in job["steps"] if s["name"] == a["upload_step"]]
        require(len(steps) == 1 and steps[0]["status"] == "completed"
                and steps[0]["conclusion"] == "success", "upload step not successful")
        if job["id"] not in logs:
            logs[job["id"]] = api.get(f"{base}/jobs/{job['id']}/logs")
        log = logs[job["id"]]
        upload_receipt(log, a)
        endpoint_art = f"{base}/artifacts/{a['id']}"
        metadata = api.json(endpoint_art)
        require(metadata["name"] == a["name"], "artifact name")
        require(timestamp(job["started_at"]) <= timestamp(metadata["created_at"])
                <= timestamp(job["completed_at"]), "artifact outside producer interval")
        target = output / f"{a['id']}.zip"
        api.get(endpoint_art + "/zip", target)
        pin = {"artifact_id": a["id"], "run_id": p["run_id"], "zip_sha256": a["zip_sha256"]}
        with checked_zip(target, pin, metadata, run, p["repository"], producer) as z:
            require(z.testzip() is None, "ZIP CRC")
        selected.append(dict(a, job_id=job["id"], producer_attempt=job["run_attempt"],
                             producer_started_at=job["started_at"], producer_completed_at=job["completed_at"],
                             job_log_sha256=sha(log)))
    # Reject a rerun started while bytes were being fetched. The final successful
    # run is used for same-run identity; historical producer success is per-job.
    run_identity(api.json(root), p, p["run_attempt"], True)
    receipt = {"schema": 1, "status": "ACQUIRED_ONLY", "policy_sha256": sha(canonical(p)),
               "repository": p["repository"], "head_sha": p["head_sha"], "run_id": p["run_id"],
               "run_attempt": p["run_attempt"], "workflow_id": p["workflow_id"],
               "required_jobs": {n: j["id"] for n, j in jobs.items()}, "artifacts": selected,
               "distribution_authorized": False, "publication_authorized": False}
    temp = output / ".receipt.tmp"
    temp.write_bytes(canonical(receipt) + b"\n")
    temp.replace(output / "acquisition-receipt.json")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    collect(GitHubReadOnly(), load(args.policy.read_bytes()), args.output)
