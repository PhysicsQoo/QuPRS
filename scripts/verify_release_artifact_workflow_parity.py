#!/usr/bin/env python3
"""Require a single read-only release candidate builder, including on tag paths."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github/workflows/release-artifact-ci.yml"
PUBLISH = ROOT / ".github/workflows/python-publish.yml"
WHEEL = ROOT / ".github/workflows/platform-wheel-ci.yml"
CALL = """  verify_release_ref:
    name: Release candidate validation
    if: ${{ github.event_name != 'workflow_dispatch' || !inputs.recover_tag }}
    permissions:
      contents: read
    uses: ./.github/workflows/release-artifact-ci.yml
"""
NO_TAG = "    if: ${{ !(github.event_name == 'push' && github.ref_type == 'tag') }}"
NON_TAG_STEP = "        if: github.event_name != 'push' || github.ref_type != 'tag'"


def jobs(text):
    if text.count("\njobs:\n") != 1:
        raise ValueError("Missing or duplicate jobs block")
    tail = text.split("\njobs:\n", 1)[1]
    starts = list(re.finditer(r"^  ([a-z][a-z0-9_]*):[ \t]*$", tail, re.M))
    result = {}
    for i, match in enumerate(starts):
        name = match[1]
        if name in result:
            raise ValueError("Duplicate job: " + name)
        result[name] = tail[match.start():starts[i+1].start() if i+1 < len(starts) else len(tail)]
    return result


def validate(candidate, publisher, wheel):
    c, p, w = jobs(candidate), jobs(publisher), jobs(wheel)
    if set(c) != {"verify_release_ref", "platform_wheels", "build_sdist", "sdist_install"}:
        raise ValueError("Unexpected candidate job inventory")
    if set(w) != {"build_wheels", "artifact_install"}:
        raise ValueError("Unexpected platform job inventory")
    if p["verify_release_ref"].split("\n\n", 1)[0].rstrip() != CALL.rstrip():
        raise ValueError("Publisher must call read-only candidate validation once")
    if any(name in p for name in ("platform_wheels", "build_sdist", "sdist_install", "build_wheels", "artifact_install")):
        raise ValueError("Duplicate publisher builder")
    for name in ("platform_wheels", "build_sdist", "sdist_install"):
        if c[name].count(NO_TAG) != 1:
            raise ValueError("Tag-time build not forbidden: " + name)
    if "inputs.recover_tag" in candidate:
        raise ValueError("Undefined recovery input in reusable workflow")
    if "uses: ./.github/workflows/platform-wheel-ci.yml" not in c["platform_wheels"]:
        raise ValueError("Missing single platform builder")
    for name in ("Verify reproducible locked native crate archives without publishing",
                 "Retain the verified original crate archive",
                 "Verify integrated release evidence contracts before native build"):
        if f"      - name: {name}\n{NON_TAG_STEP}\n" not in c["verify_release_ref"]:
            raise ValueError("Tag-time candidate-only step not forbidden: " + name)
    if "RAWMOCS_NATIVE_DISTRIBUTION_HOLD" not in c["verify_release_ref"]:
        raise ValueError("Missing immutable approval preflight")
    if any(token in candidate + wheel for token in ("id-token: write", "contents: write", "pypi-release-sdist", "pypi-release-wheels")):
        raise ValueError("Candidate workflow contains publication privilege or duplicate artifact")
    if any(token in publisher for token in ("python -m build --sdist", "pypa/cibuildwheel@", "uses: ./.github/workflows/platform-wheel-ci.yml")):
        raise ValueError("Publisher contains independent Python build")
    return True


def main():
    texts = CI.read_text(), PUBLISH.read_text(), WHEEL.read_text()
    validate(*texts)
    if "--self-test" in sys.argv:
        a, b, c = texts
        mutations = [
            (a.replace(NO_TAG, "    if: true", 1), b, c),
            (a, b.replace("uses: ./.github/workflows/release-artifact-ci.yml", "runs-on: ubuntu-latest", 1), c),
            (a, b + "\n  build_sdist:\n    runs-on: ubuntu-latest\n", c),
            *[(a.replace(f"      - name: {name}\n{NON_TAG_STEP}\n",
                         f"      - name: {name}\n        if: true\n", 1), b, c)
              for name in ("Verify reproducible locked native crate archives without publishing",
                           "Retain the verified original crate archive",
                           "Verify integrated release evidence contracts before native build")],
            (a, b, c.replace("contents: read", "contents: write", 1)),
            (a.replace("RAWMOCS_NATIVE_DISTRIBUTION_HOLD", "no-approval", 1), b, c),
        ]
        for mutated in mutations:
            if mutated == texts:
                raise AssertionError("Negative mutation did not change input")
            try:
                validate(*mutated)
            except ValueError:
                continue
            raise AssertionError("Negative mutation accepted")
        print("Single builder negative mutation checks PASS", len(mutations))
    else:
        print("PASS: single candidate builder, no tag-time Python or crate compilation")


if __name__ == "__main__":
    main()
