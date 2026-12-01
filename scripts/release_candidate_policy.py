"""Read-only Release-Ready package acquisition policy.

A protected caller pins the run request. Artifact identities come from GitHub,
not candidate-provided lists. This is not a tree/closure or publication seal.
"""
from release_acquire import attempt_jobs, collect, positive, run_identity, select_jobs, timestamp, validate_policy
from release_evidence import canonical, digest, require, sha

REPOSITORY = "PhysicsQoo/QuPRS"
REPOSITORY_ID = 1000013052
WORKFLOW = ".github/workflows/release-ready-main.yml"
PLATFORMS = ("ubuntu-latest", "ubuntu-24.04-arm", "macos-15-intel", "macos-15")
PYTHONS = ("3.11", "3.12", "3.13", "3.14")
REF_JOB = "Installed artifacts / Verify version and release ref"
SDIST_JOB = "Installed artifacts / Build source distribution"


def wheel_prefix(os):
    return f"Installed artifacts / Platform wheels ({os}) / "


def required_inventory():
    jobs = ["Source correctness / Pytest push source admission", REF_JOB, SDIST_JOB,
            "Release builder/drift parity", "Release policy negative tests", "Release-Ready / Required"]
    jobs += [f"Installed artifacts / Sdist smoke ({os}, py3.12)" for os in ("ubuntu-latest", "macos-15")]
    artifacts = {
        "quprs-crate-admission": (REF_JOB, "Retain the verified original crate archive"),
        "all-builds-dist-sdist": (SDIST_JOB, "Upload sdist artifact (for all builds - general purpose)"),
        "quprs-native-rust-source-candidate": (SDIST_JOB, "Upload shared native Rust source candidate"),
        "quprs-registry-notice-payload": (SDIST_JOB, "Upload shared registry notice payload"),
    }
    for os in ("ubuntu-latest", "macos-15"):
        artifacts[f"quprs-sdist-smoke-{os}-3.12"] = (f"Installed artifacts / Sdist smoke ({os}, py3.12)", "Upload exact sdist smoke receipt")
    for os in PLATFORMS:
        builder = wheel_prefix(os) + "Build wheels on " + os
        jobs.append(builder)
        artifacts["all-builds-dist-wheels-" + os] = (builder, "Upload wheel artifacts (for all builds - general purpose)")
        artifacts["quprs-wheel-linkage-" + os] = (builder, "Upload exact wheel linkage evidence")
        for py in PYTHONS:
            source = f"Source correctness / build ({py}, {os})"
            jobs.extend((source, wheel_prefix(os) + f"Wheel smoke ({os}, py{py})"))
            artifacts[f"pytest-results-xml-{os}-{py}"] = (source, "Upload pytest XML results")
            artifacts[f"quprs-wheel-smoke-{os}-{py}"] = (wheel_prefix(os) + f"Wheel smoke ({os}, py{py})", "Upload exact wheel smoke receipt")
    return sorted(jobs), artifacts


def transport_name(logical, attempt):
    # Other historical evidence keeps its names until its own producer is migrated.
    if logical.startswith(("all-builds-dist-", "quprs-wheel-smoke-", "quprs-sdist-smoke-")):
        return f"{logical}-attempt-{attempt}"
    return logical


def artifact_pages(api, endpoint):
    rows, total = [], None
    for page in range(1, 1001):
        result = api.json(f"{endpoint}/artifacts?per_page=100&page={page}")
        if total is None:
            total = result["total_count"]
        batch = result["artifacts"]
        require(type(total) is int and total >= 0 and result["total_count"] == total
                and isinstance(batch, list) and len(batch) <= 100, "artifact pagination")
        rows.extend(batch)
        require(len(rows) <= total, "artifact inventory overflow")
        if len(rows) == total:
            require(len({a["id"] for a in rows}) == total, "duplicate artifact ID")
            return rows
        require(len(batch) == 100, "incomplete artifact inventory")
    raise ValueError("artifact pagination limit")


def compile_policy(api, request, trusted_request_sha):
    require(digest(trusted_request_sha) and sha(canonical(request)) == trusted_request_sha, "untrusted run request")
    require(set(request) == {"schema", "run_id", "run_attempt", "workflow_id", "head_sha", "event"}
            and type(request["schema"]) is int and request["schema"] == 1, "run request schema")
    require(request["event"] in ("pull_request", "workflow_dispatch"), "unexpected candidate event")
    jobs, artifacts = required_inventory()
    p = {k: v for k, v in request.items() if k != "schema"}
    p.update(repository=REPOSITORY, repository_id=REPOSITORY_ID, workflow_path=WORKFLOW,
             required_jobs=jobs, artifacts=[])
    require(all(positive(p[k]) for k in ("run_id", "run_attempt", "workflow_id")), "run IDs")
    root = f"repos/{REPOSITORY}/actions/runs/{p['run_id']}"
    run_identity(api.json(root), p, p["run_attempt"], True)
    attempts = []
    for number in range(1, p["run_attempt"] + 1):
        endpoint = f"{root}/attempts/{number}"
        run_identity(api.json(endpoint), p, number, number == p["run_attempt"])
        attempts.append(attempt_jobs(api, endpoint))
    selected = select_jobs(p, attempts)
    rows = artifact_pages(api, root)
    for logical, (job_name, upload_step) in sorted(artifacts.items()):
        job = selected[job_name]
        name = transport_name(logical, job["run_attempt"])
        # Previous executions may leave immutable artifacts. Only this producer's
        # actual interval is eligible; ambiguity is never resolved by newest ID.
        eligible = [a for a in rows if a["name"] == name and
                    timestamp(job["started_at"]) <= timestamp(a["created_at"]) <= timestamp(job["completed_at"])]
        require(len(eligible) == 1, "missing or ambiguous current artifact: " + name)
        a = eligible[0]
        link = a["workflow_run"]
        value = a["digest"]
        require(a["expired"] is False and positive(a["id"]) and isinstance(value, str)
                and value.startswith("sha256:") and digest(value[7:]) and link["id"] == p["run_id"]
                and link["head_sha"] == p["head_sha"] and link["repository_id"] == link["head_repository_id"] == REPOSITORY_ID,
                "untrusted artifact: " + name)
        p["artifacts"].append(dict(id=a["id"], name=name, zip_sha256=value[7:], job=job_name, upload_step=upload_step))
    validate_policy(p)
    run_identity(api.json(root), p, p["run_attempt"], True)
    return p


def acquire_candidate(api, request, trusted_request_sha, output):
    """Discover immutable IDs then recheck original jobs/logs and ZIP bytes."""
    policy = compile_policy(api, request, trusted_request_sha)
    return collect(api, policy, output)
