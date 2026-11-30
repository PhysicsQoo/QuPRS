#!/usr/bin/env python3
"""Evaluate exact-SHA GitHub Pages Actions evidence without trusting other runs.

This helper is deliberately pure/offline-testable. A cancelled duplicate run
must never hide an already successful deployment of the same immutable commit.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import subprocess
import time
from pathlib import Path


def deployment_status(payload: dict, sha: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected an exact 40-character commit SHA")
    if not isinstance(payload, dict) or not isinstance(payload.get("workflow_runs"), list):
        raise ValueError("Expected GitHub Actions workflow_runs collection")
    runs = []
    for run in payload["workflow_runs"]:
        if not isinstance(run, dict):
            raise ValueError("Malformed GitHub Actions run")
        if (run.get("name") == "pages build and deployment"
                and run.get("head_branch") == "gh-pages"
                and run.get("head_sha") == sha):
            runs.append(run)
    if not runs:
        return "absent"
    conclusions = [run.get("conclusion") for run in runs]
    if any(run.get("status") == "completed" and result == "success"
           for run, result in zip(runs, conclusions)):
        return "success"
    if any(run.get("status") in {"queued", "in_progress", "requested",
                                  "waiting", "pending"} for run in runs):
        return "active"
    if any(run.get("status") != "completed" for run in runs):
        raise ValueError("Unexpected Pages run status")
    if any(result in {"failure", "timed_out", "action_required",
                       "startup_failure"} for result in conclusions):
        return "failed"
    if all(result in {"cancelled", "skipped", "neutral", "stale"}
           for result in conclusions):
        return "cancelled"
    raise ValueError("Unexpected completed Pages run conclusion")


def wait_for_deployment(sha, tree_at, latest_head, get_runs, request_build,
                        *, clock=time.monotonic, sleep=time.sleep,
                        timeout=900, fallback_delay=75):
    """Confirm a deployed revision with exactly the reviewed owned subtree."""
    expected = tree_at(sha)
    deadline = clock() + timeout
    fallback_after = clock() + fallback_delay
    fallback_requested = False
    while clock() < deadline:
        latest = latest_head()
        if tree_at(latest) != expected:
            raise RuntimeError("Owned Pages tree changed during deployment")
        # A sibling publication may supersede the original deployment SHA.
        # Never accept it unless the complete owned tree is unchanged.
        sha = latest
        try:
            payload = get_runs()
        except subprocess.CalledProcessError:
            sleep(10)
            continue
        status = deployment_status(payload, sha)
        print(f"Pages deployment for {sha}: {status}", file=sys.stderr)
        if status == "success":
            # Check that ownership still holds immediately before returning.
            if tree_at(latest_head()) != expected:
                raise RuntimeError("Owned Pages tree changed after deployment")
            return sha
        if status == "failed":
            raise RuntimeError(f"Pages deployment failed for {sha}")
        if status in {"absent", "cancelled"} and not fallback_requested and clock() >= fallback_after:
            request_build()
            fallback_requested = True
        sleep(10)
    raise RuntimeError("Pages deployment deadline exceeded")


def wait_cli(args):
    if not args.repo or not args.path or not args.repository:
        raise ValueError("Wait mode requires repo, path and repository")
    def git(*parts):
        return subprocess.check_output(["git", "-C", str(args.repo), *parts], text=True).strip()
    def latest():
        git("fetch", "--no-tags", "origin", "refs/heads/gh-pages")
        return git("rev-parse", "FETCH_HEAD")
    def tree_at(sha):
        return git("rev-parse", f"{sha}:{args.path}")
    def runs():
        return json.loads(subprocess.check_output([
            "gh", "api", f"repos/{args.repository}/actions/runs?branch=gh-pages&per_page=100"
        ], text=True))
    def request():
        subprocess.run(["gh", "api", "--method", "POST",
                        f"repos/{args.repository}/pages/builds"],
                       check=True, stdout=subprocess.DEVNULL)
    print(wait_for_deployment(args.sha, tree_at, latest, runs, request))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sha", required=True)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--path", choices=["docs", "playground"])
    parser.add_argument("--repository")
    arguments = parser.parse_args()
    try:
        if arguments.repo or arguments.path or arguments.repository:
            wait_cli(arguments)
        else:
            payload = json.load(sys.stdin)
            print(deployment_status(payload, arguments.sha))
    except (ValueError, TypeError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Invalid Pages Actions response: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
