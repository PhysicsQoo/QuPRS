"""Offline scheduling contracts; synthetic receipts are never measured evidence."""
import hashlib
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from benchmarks.codspeed.ci_shard_plan import adaptive_plan, audit_adaptive_plans
from scripts.fetch_codspeed_shard_history import history_row, fetch_history

SHA = "a" * 40


def fixture():
    weights = {f"case-{i}": i * 100 for i in range(8)}
    run = dict(id=7, head_sha=SHA, run_attempt=2, status="completed", conclusion="success")
    report = dict(schema="quprs-codspeed-cross-instrument-v2", head_sha=SHA,
                  simulation_scope="verification_cpu_subprocess_included", evidence_collection="COMPLETE",
                  simulation_uris=list(weights), ci_shard_plan=dict(schema="quprs-ci-shard-plan-v1",
                  case_cost_us=weights, baseline_assignment={k:i%5 for i,k in enumerate(weights)}, case_count=len(weights)))
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr("cross-instrument-report.json", json.dumps(report))
    data = stream.getvalue()
    artifact = dict(id=12, name="quprs-cross-instrument-audit-attempt-2", expired=False,
                    size_in_bytes=len(data), digest="sha256:"+hashlib.sha256(data).hexdigest(),
                    workflow_run=dict(id=7, head_sha=SHA))
    return run, artifact, data


class HistoryContracts(unittest.TestCase):
    def test_exact_successful_artifact_only(self):
        run, artifact, data = fixture()
        row = history_row(run, artifact, data)
        self.assertEqual(row["run_id"], 7)
        for bad in ({**artifact, "digest": "sha256:"+"0"*64}, {**artifact, "expired": True},
                    {**artifact, "name": "quprs-cross-instrument-audit-attempt-1"}):
            with self.assertRaises(ValueError):
                history_row(run, bad, data)
        with self.assertRaises(ValueError):
            history_row({**run,"conclusion":"failure"},artifact,data)

    def test_network_unavailable_falls_back(self):
        with patch("scripts.fetch_codspeed_shard_history.subprocess.check_output", side_effect=OSError("offline")):
            self.assertEqual(fetch_history("owner/repo", 9, "topic"), [])

    def test_adaptive_plan_changed_inventory_and_actual_ownership(self):
        history = [history_row(*fixture())]
        names = ["case-2", "case-3", "case-4", "case-5", "case-7", "new"]
        plan = adaptive_plan(names, history, sha=SHA)
        self.assertEqual(plan, adaptive_plan(list(reversed(names)), history, sha=SHA))
        self.assertEqual(plan["weights_us"]["case-7"],700)
        self.assertEqual(plan["origins"]["new"],"cold")
        self.assertEqual(set(plan["assignment"]),set(names))
        plans={i:plan for i in range(5)}
        self.assertEqual(audit_adaptive_plans(plans,plan["assignment"],SHA),plan)
        mixed={**plans,1:{**plan,"sha":"b"*40}}
        with self.assertRaises(ValueError):
            audit_adaptive_plans(mixed,plan["assignment"],SHA)
        wrong=dict(plan["assignment"]);wrong[names[0]]=(wrong[names[0]]+1)%5
        with self.assertRaises(ValueError):
            audit_adaptive_plans(plans,wrong,SHA)

    def test_cold_start_nonempty_even_with_small_costs(self):
        names=list("abcde")
        plan=adaptive_plan(names,[],seed=dict.fromkeys(names,1))
        self.assertEqual(set(plan["assignment"].values()),set(range(5)))
        self.assertEqual(set(plan["assignment"]),set(names))
