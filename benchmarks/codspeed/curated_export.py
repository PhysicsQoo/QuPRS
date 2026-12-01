"""Bind original instrument export to qualified arms and actual outcomes."""
import hashlib
import json
from pathlib import Path

from benchmarks.codspeed.ci_shard_plan import validate_receipt

PREFIX = "benchmarks/codspeed/test_curated_e2e.py::test_curated_e2e_simulation"
BACKENDS = ("python", "rust")


def uri(arm):
    return f"{PREFIX}[{arm['case_id']}-{arm['backend']}-{arm['solver']}-curated-e2e-v1]"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def audit_export(plans, receipt_hashes, raw, outcomes, manifest, *, head, tree, run_id):
    if (not isinstance(run_id, str) or not run_id.strip()
            or manifest.get("sha") != head or manifest.get("tree_sha") != tree
            or manifest.get("fixture_revision_sha") != head
            or manifest.get("family") != "curated-cpu"
            or manifest.get("suite_id") != "quprs-curated-e2e-simulation-v1"
            or manifest.get("instrument") != "simulation"
            or manifest.get("simulation_track_subprocess") is not True
            or manifest.get("measurement_status") != "uploaded_by_codspeed_action"
            or manifest.get("measurement_sha256") != sha(raw)):
        raise ValueError("missing or mismatched instrument provenance")
    if set(plans) != set(BACKENDS) or set(receipt_hashes) != set(BACKENDS):
        raise ValueError("both backend qualification receipts required")
    expected = {}
    for backend, arms in plans.items():
        for arm in arms:
            name = uri(arm)
            if arm["backend"] != backend or name in expected:
                raise ValueError("invalid or duplicate planned arm")
            expected[name] = arm
    if not expected or any(not plans[b] for b in BACKENDS):
        raise ValueError("empty qualified backend")
    data = json.loads(raw)
    measured = [row["uri"] for row in data["benchmarks"]]
    if len(measured) != len(set(measured)) or set(measured) != set(expected):
        raise ValueError("original export inventory differs from plan")
    # Simulation pytest export can be identity-only; CPU metrics live in CodSpeed.
    identity_only = data.get("evidence_kind") == "identity_only_no_local_cpu_metrics"
    if identity_only and any(row.get("measurement_provenance") != "pytest_passed_case_identity_only"
                             or row.get("metric_location") != "CodSpeed service"
                             for row in data["benchmarks"]):
        raise ValueError("inconsistent identity-only export")
    costs = validate_receipt(data.get("quprs_ci_elapsed"), expected)
    index = {row["uri"]: row for row in outcomes}
    if len(outcomes) != len(index) or set(index) != set(expected):
        raise ValueError("actual outcome inventory differs from plan")
    for name, arm in expected.items():
        row = index[name]
        if (any(row.get(k) != v for k, v in arm.items())
                or row.get("source_sha") != head
                or row.get("qualification_receipt_sha256") != receipt_hashes[arm["backend"]]
                or row.get("solver_invoked") is not (arm["route"] == "WMC_INVOKED")
                or row.get("observed_verdict") != arm["verdict"]
                or row.get("observed_route") != arm["route"]
                or row.get("performance_certified") is not False):
            raise ValueError("measured outcome does not match qualified arm: " + name)
    return dict(schema="quprs-curated-simulation-evidence-v1",
                status="CURATED_PILOT_EVIDENCE_COMPLETE_NOT_PROMOTED",
                sha=head, tree_sha=tree, codspeed_run_id=run_id,
                measurement_sha256=sha(raw), qualification_receipt_sha256=receipt_hashes,
                measured_uris=sorted(expected),
                backend_counts={b: len(plans[b]) for b in BACKENDS},
                export_scope="identity_only" if identity_only else "instrument_export_inventory",
                numeric_cpu_metrics_location="CodSpeed service",
                scheduling_cost_unit="pytest_report_duration_microseconds",
                case_scheduling_cost_us=costs,
                performance_certified=False)


def load_plans(folder, suite, hashes, *, head, tree):
    from benchmarks.codspeed.curated_plan import build_plan
    plans, receipt_hashes, documents = {}, {}, {}
    for backend in BACKENDS:
        payload = (Path(folder) / f"qualification-{backend}.json").read_bytes()
        documents[backend] = json.loads(payload)
        plans[backend] = build_plan(documents[backend], suite, hashes,
                                    sha=head, tree=tree, backend=backend)
        receipt_hashes[backend] = sha(payload)
    if (documents["python"].get("source_oracle_producer_sha256") is not None
            or documents["rust"].get("source_oracle_producer_sha256") != receipt_hashes["python"]
            or {r["case_id"]: r["oracle"] for r in documents["python"]["records"]}
               != {r["case_id"]: r["oracle"] for r in documents["rust"]["records"]}):
        raise ValueError("shared source oracle receipt mismatch")
    return plans, receipt_hashes
