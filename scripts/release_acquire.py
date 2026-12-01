"""Read-only exact-attempt acquisition; a trusted caller supplies policy, not a PR.

The GitHub API and reviewed producer workflow are trust boundaries. Upload logs
are corroborating provenance, not cryptographic attestations or authorization.
"""
import argparse
import re
import subprocess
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


def collect(api, policy, output):
    validate_policy(policy)
    p = policy
    base = f"repos/{p['repository']}/actions"
    endpoint = f"{base}/runs/{p['run_id']}/attempts/{p['run_attempt']}"
    run = api.json(endpoint)
    require(run["id"] == p["run_id"] and run["run_attempt"] == p["run_attempt"]
            and run["workflow_id"] == p["workflow_id"] and run["event"] == p["event"]
            and run["head_sha"] == p["head_sha"] and run["path"] == p["workflow_path"]
            and run["status"] == "completed" and run["conclusion"] == "success", "run identity")
    for k in ("repository", "head_repository"):
        require(run[k]["id"] == p["repository_id"] and run[k]["full_name"] == p["repository"], "run repository")
    all_jobs = attempt_jobs(api, endpoint)
    jobs = {}
    for name in p["required_jobs"]:
        found = [j for j in all_jobs if j["name"] == name]
        require(len(found) == 1, "missing or ambiguous job: " + name)
        job = found[0]
        require(positive(job["id"]) and job["run_id"] == p["run_id"] and job["head_sha"] == p["head_sha"]
                and job["status"] == "completed" and job["conclusion"] == "success", "job not successful: " + name)
        jobs[name] = job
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
        target = output / f"{a['id']}.zip"
        api.get(endpoint_art + "/zip", target)
        pin = {"artifact_id": a["id"], "run_id": p["run_id"], "zip_sha256": a["zip_sha256"]}
        with checked_zip(target, pin, metadata, run, p["repository"], producer) as z:
            require(z.testzip() is None, "ZIP CRC")
        selected.append(dict(a, job_id=job["id"], job_log_sha256=sha(log)))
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
