"""Verify acquired package and installed-smoke bytes against a trusted checkout.

The caller independently pins the acquisition receipt and reviewed checkout.
This verifies package evidence, not the full release closure or authorization.
"""
import hashlib
from contextlib import contextmanager

from release_acquire import positive
from release_candidate_policy import PLATFORMS, PYTHONS, REPOSITORY, required_inventory, transport_name
from release_collect import open_zip
from release_evidence import canonical, digest, load, require, sha
from release_package_receipt import validate_context


def verify_matrix(folder, request, trusted_request_sha):
    require(digest(trusted_request_sha) and sha(canonical(request)) == trusted_request_sha, "untrusted matrix request")
    require(set(request) == {"schema", "head_sha", "revision", "tree", "run_id", "run_attempt", "workflow_id", "acquisition_sha256"}
            and type(request["schema"]) is int and request["schema"] == 1, "matrix request schema")
    require(positive(request["workflow_id"]) and digest(request["acquisition_sha256"]), "matrix request pins")
    require(isinstance(request["head_sha"], str) and len(request["head_sha"]) == 40
            and all(c in "0123456789abcdef" for c in request["head_sha"]), "API head SHA")
    ctx = {k: request[k] for k in ("run_id", "run_attempt", "revision", "tree")}
    ctx["repository"] = REPOSITORY
    validate_context(ctx)
    receipt = load((folder / "acquisition-receipt.json").read_bytes())
    require(sha(canonical(receipt)) == request["acquisition_sha256"], "acquisition receipt pin")
    require(type(receipt["schema"]) is int and receipt["schema"] == 1 and receipt["status"] == "ACQUIRED_ONLY"
            and receipt["repository"] == REPOSITORY and digest(receipt["policy_sha256"])
            and all(receipt[k] == request[k] for k in ("head_sha", "run_id", "run_attempt", "workflow_id"))
            and receipt["distribution_authorized"] is False and receipt["publication_authorized"] is False, "acquisition identity")
    jobs, inventory = required_inventory()
    ids = receipt["required_jobs"]
    require(set(ids) == set(jobs) and all(positive(v) for v in ids.values()) and len(set(ids.values())) == len(jobs), "required job inventory")
    rows = receipt["artifacts"]
    require(isinstance(rows, list) and len(rows) == len(inventory), "required artifact inventory")
    selected, used_ids = {}, set()
    for row in rows:
        attempt = row["producer_attempt"]
        require(positive(attempt) and attempt <= request["run_attempt"] and positive(row["id"])
                and row["id"] not in used_ids and digest(row["zip_sha256"]) and digest(row["job_log_sha256"]), "producer artifact identity")
        match = [logical for logical, (job, step) in inventory.items()
                 if row["name"] == transport_name(logical, attempt) and row["job"] == job
                 and row["upload_step"] == step and row["job_id"] == ids[job]]
        require(len(match) == 1 and match[0] not in selected, "artifact producer mismatch")
        selected[match[0]] = row
        used_ids.add(row["id"])
    require(set(selected) == set(inventory), "missing artifact slot")

    @contextmanager
    def archive(row):
        with (folder / f"{row['id']}.zip").open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == row["zip_sha256"], "acquired ZIP changed")
            f.seek(0)
            with open_zip(f) as z:
                yield z

    def json_member(z, name):
        require(name in z.namelist() and not z.getinfo(name).is_dir() and z.getinfo(name).file_size <= 1024 * 1024, "receipt member")
        raw = z.read(name)
        return load(raw), sha(raw)

    assets = {}
    for kind, platform, consumers in [("wheel", os, [(os, py) for py in PYTHONS]) for os in PLATFORMS] + [
            ("sdist", "shared", [(os, "3.12") for os in ("ubuntu-latest", "macos-15")])]:
        logical = "all-builds-dist-wheels-" + platform if kind == "wheel" else "all-builds-dist-sdist"
        producer = selected[logical]
        producer_ctx = dict(ctx, run_attempt=producer["producer_attempt"])
        with archive(producer) as z:
            build, build_sha = json_member(z, "build-receipt.json")
            names = [n for n in z.namelist() if n != "build-receipt.json"]
            suffix = ".whl" if kind == "wheel" else ".tar.gz"
            require(len(names) == 1 and "/" not in names[0] and names[0].endswith(suffix), "package ZIP inventory")
            name = names[0]
            size = z.getinfo(name).file_size
            require(size > 0, "empty package")
            with z.open(name) as stream:
                package = dict(name=name, bytes=size, sha256=hashlib.file_digest(stream, "sha256").hexdigest())
            expected = dict(schema=1, status="PACKAGE_BUILT", kind=kind, platform=platform, checkout=producer_ctx, package=package)
            require(canonical(build) == canonical(expected), "build receipt mismatch")
        require(name not in assets, "duplicate distribution filename")
        checks = {}
        for os, py in consumers:
            smoke = selected[f"quprs-{kind}-smoke-{os}-{py}"]
            consumer_ctx = dict(ctx, run_attempt=smoke["producer_attempt"])
            require(producer_ctx["run_attempt"] <= consumer_ctx["run_attempt"], "consumer predates producer")
            with archive(smoke) as z:
                require(z.namelist() == ["package-smoke.json"], "smoke ZIP inventory")
                actual, witness_sha = json_member(z, "package-smoke.json")
                expected = dict(schema=1, status="INSTALLED_SMOKE_PASS", kind=kind, platform=os, python_version=py,
                                artifact_id=producer["id"], producer=producer_ctx, consumer=consumer_ctx,
                                package=package, build_receipt_sha256=build_sha)
                require(canonical(actual) == canonical(expected), "installed smoke receipt mismatch")
            checks[f"{os}/{py}"] = dict(artifact_id=smoke["id"], job_id=smoke["job_id"],
                                         attempt=smoke["producer_attempt"], sha256=witness_sha)
        assets[name] = dict(package, artifact_id=producer["id"], producer_job_id=producer["job_id"],
                            producer_attempt=producer["producer_attempt"], build_receipt_sha256=build_sha, smoke=checks)
    return dict(schema=1, status="PACKAGE_MATRIX_VERIFIED_ONLY", repository=REPOSITORY,
                head_sha=request["head_sha"], revision=ctx["revision"], tree=ctx["tree"], run_id=ctx["run_id"],
                run_attempt=ctx["run_attempt"], acquisition_sha256=request["acquisition_sha256"],
                request_sha256=trusted_request_sha, assets=assets, distribution_authorized=False, publication_authorized=False)
