#!/usr/bin/env python3
"""Validate the complete same-run curated Simulation evidence bundle."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.curated_export import audit_export, load_plans, sha
from benchmarks.codspeed.curated_qualification import SUITE
from benchmarks.codspeed.suite_compat import candidate_source_hashes, load_catalog, normalize_manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--measurement", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--sha", required=True)
    a = p.parse_args()
    head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], text=True).strip()
    if head != a.sha:
        raise ValueError("audit checkout mismatch")
    suite = next(s for s in load_catalog()["suites"] if s["suite_id"] == SUITE)
    hashes = candidate_source_hashes(suite, ROOT)
    plans, receipt_hashes = load_plans(a.folder, suite, hashes, head=head, tree=tree)
    manifest_bytes = a.manifest.read_bytes()
    manifest = json.loads(manifest_bytes)
    normalize_manifest(manifest)
    if manifest.get("candidate_fixture_sha256") != hashes:
        raise ValueError("manifest fixture hash mismatch")
    outcome_bytes = (a.folder / "outcomes.jsonl").read_bytes()
    result = audit_export(plans, receipt_hashes, a.measurement.read_bytes(),
                          [json.loads(x) for x in outcome_bytes.splitlines()],
                          manifest, head=head, tree=tree,
                          run_id=os.environ.get("CODSPEED_RUN_ID"))
    result.update(manifest_sha256=sha(manifest_bytes), outcome_sha256=sha(outcome_bytes),
                  github_run_id=os.environ.get("GITHUB_RUN_ID"),
                  github_run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"))
    with (a.folder / "curated-audit.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(result["status"], result["backend_counts"])


if __name__ == "__main__":
    main()
