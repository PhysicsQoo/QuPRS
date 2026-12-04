#!/usr/bin/env python3
"""Check the single read-only artifact owner and its explicit callers."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
CALL = "uses: ./.github/workflows/release-artifact-ci.yml"
JOBS = ("verify_release_ref", "platform_wheels", "build_sdist", "sdist_install")


def check(candidate: str, publisher: str, release: str) -> None:
    for name in JOBS:
        if len(re.findall(r"^  " + name + r":$", candidate, re.M)) != 1:
            raise ValueError("Missing or duplicate candidate job: " + name)
    for name in JOBS[1:]:
        if re.search(r"^  " + name + r":$", publisher, re.M):
            raise ValueError("Duplicate publisher build/smoke job: " + name)
    if CALL in publisher or release.count(CALL) != 1:
        raise ValueError("Only Release-Ready may call the shared artifact matrix")
    if not re.search(r"^  workflow_dispatch:$", candidate, re.M):
        raise ValueError("Manual package validation must use the read-only owner")
    if re.search(r"^  pull_request:$", publisher, re.M) or not re.search(r"^  pull_request:\n    branches: \[dev\]$", candidate, re.M):
        raise ValueError("Packaging PRs must use the read-only owner, not Publisher")
    if "id-token: write" in candidate or "contents: write" in candidate:
        raise ValueError("Candidate validation must remain read-only")


def main() -> None:
    candidate, publisher, release = (
        (WORKFLOWS / name).read_text()
        for name in ("release-artifact-ci.yml", "python-publish.yml", "release-ready-main.yml")
    )
    check(candidate, publisher, release)
    if "--self-test" in sys.argv:
        try:
            check(candidate, publisher+"\n"+CALL, release)
        except ValueError:
            print("Single-owner negative mutation check PASS")
        else:
            raise AssertionError("Publisher matrix call accepted")
    print("PASS: one read-only build and installed smoke definition")


if __name__ == "__main__":
    main()
