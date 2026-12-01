#!/usr/bin/env python3
"""Audit representative benchmark outcomes from pytest JUnit XML.

Scientific INCONCLUSIVE_RESOURCE must never be reported as a proved equivalence.
An incomplete performance sample is distinct from a planned pytest skip.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
from pathlib import Path
import runpy
import sys
import subprocess
import xml.etree.ElementTree as ET
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]

_SOURCE_EPSILON = Fraction("1e-8")  # Same public distance tolerance
_GRAPHSTATE_FILE = "graphstate_nativegates_ibm_qiskit_opt0_16.qasm"
_PINNED_SOURCE_BLOBS = (
    "ab34308febb31ea9a49e9761a988aad7017f3487:"
    "c2c6f9d04f6a8c2778415572aa247ee93e138c09"
)


def requires_distance_certificate(classname: str, name: str) -> bool:
    return (
        classname == "test_MQT"
        and name in {
            f"test_all_benchmarks[{_GRAPHSTATE_FILE}-naive-False-{tool}-{backend}]"
            for tool in ("gpmc", "ganak")
            for backend in ("python", "rust")
        }
    )


def validate_source_distance_certificate(classname: str, name: str, props: dict) -> bool:
    """Use one projective-distance threshold; sources validate provenance."""
    if not requires_distance_certificate(classname, name):
        return False
    expected = {
        "approximate_metric": "projective_hilbert_schmidt",
        "proof_provenance": "source-pinned-reduced-diagonal",
        "source_blobs": _PINNED_SOURCE_BLOBS,
    }
    if any(props.get(k) != v for k, v in expected.items()):
        return False
    if props.get("verification_status") not in (None, "PASS"):
        return False
    if props.get("observed_backend_verdict") not in {"equivalent", "equivalent*"}:
        return False
    try:
        epsilon = Fraction(props["approximate_threshold"])
        distance_squared_upper = Fraction(props["distance_squared_upper"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return False
    # No independent numeric guard. Pin to the default used by this benchmark.
    return epsilon == _SOURCE_EPSILON and 0 <= distance_squared_upper <= epsilon * epsilon


def expected_cases(catalog: Path) -> dict[tuple[str, str], str]:
    cases = runpy.run_path(str(catalog))
    expected = {}
    for filename, strategy, reverse in cases["MQT_CASES"]:
        for solver in ("gpmc", "ganak"):
            for backend in ("python", "rust"):
                name = (f"test_all_benchmarks[{filename}-{strategy}-{reverse}-"
                        f"{solver}-{backend}]")
                expected[("test_MQT", name)] = "MQT"
    for filename, strategy, reverse in cases["FEYNMAN_CASES"]:
        for backend in ("python", "rust"):
            name = f"test_all_benchmarks[{filename}-{strategy}-{reverse}-{backend}]"
            expected[("test_Feynman", name)] = "Feynman"
    if len(expected) != 32:
        raise ValueError(f"Unexpected benchmark catalog: {len(expected)} cases")
    return expected


def audit(junit: Path, catalog: Path, *, require_complete: bool = False,
          require_ganak_distribution: bool = False) -> dict:
    expected = expected_cases(catalog)
    root = ET.parse(junit).getroot()
    actual = {}
    unexpected = []
    distance_certificate_errors = []
    distance_certificates_verified = []
    for case in root.iter("testcase"):
        classname = case.get("classname", "").split(".")[-1]
        name = case.get("name", "")
        if classname not in {"test_MQT", "test_Feynman"} or not name.startswith("test_all_benchmarks["):
            continue
        key = (classname, name)
        if key not in expected or key in actual:
            unexpected.append({"class": classname, "name": name})
            continue
        if case.find("failure") is not None:
            state = "FAIL"
        elif case.find("error") is not None:
            state = "ERROR"
        elif (skipped := case.find("skipped")) is not None:
            reason = " ".join((skipped.get("message", ""), skipped.text or ""))
            state = "INCONCLUSIVE_RESOURCE" if "INCONCLUSIVE_RESOURCE" in reason else "SKIP"
        else:
            properties = {
                prop.get("name"): prop.get("value")
                for prop in case.findall("./properties/property")
            }
            if requires_distance_certificate(classname, name):
                if validate_source_distance_certificate(classname, name, properties):
                    state = "PASS"
                    distance_certificates_verified.append({"class": classname, "name": name})
                else:
                    state = "ERROR"
                    distance_certificate_errors.append({"class": classname, "name": name})
            elif "distance_squared_upper" in properties:
                state = "ERROR"
                distance_certificate_errors.append({"class": classname, "name": name})
            else:
                state = "PASS"
        actual[key] = {"group": expected[key], "status": state}
    missing = [{"class": cls, "name": name} for cls, name in expected if (cls, name) not in actual]
    counts = {name: sum(entry["status"] == name for entry in actual.values())
              for name in ("PASS", "FAIL", "ERROR", "INCONCLUSIVE_RESOURCE", "SKIP")}
    by_group = {group: {name: sum(entry == {"group": group, "status": name}
                                  for entry in actual.values()) for name in counts}
                for group in ("MQT", "Feynman")}
    problems = []
    distribution_status = "NOT_REQUIRED"
    if require_ganak_distribution:
        # The full Python suite already runs this actual pinned binary audit.
        # Require its unique successful JUnit row instead of launching the
        # same --version subprocess again in a standalone CI step.
        rows = [case for case in root.iter("testcase")
                if case.get("classname", "").split(".")[-1] == "test_ganak_distribution"
                and case.get("name") == "test_packaged_binary_provenance"]
        if len(rows) == 1 and all(rows[0].find(tag) is None
                                  for tag in ("failure", "error", "skipped")):
            distribution_status = "PASS"
        else:
            distribution_status = "BLOCKED"
            problems.append("missing, duplicate, skipped or failed packaged Ganak provenance test")
    if unexpected:
        problems.append("unexpected or duplicate benchmark identities")
    if distance_certificate_errors:
        problems.append("unverified source-distance evidence")
    if missing:
        problems.append("benchmark cases absent from JUnit evidence")
    if counts["FAIL"] or counts["ERROR"]:
        problems.append("benchmark contained definitive failures")
    # Missing benchmark coverage is not a scientific wrong-answer verdict.
    # A whole cohort can be resource-limited without proving any false result.
    advisories = []
    for group, values in by_group.items():
        if values["PASS"] == 0:
            advisories.append(
                f"no completed positive benchmark in {group} cohort; "
                "resource/coverage evidence remains UNVERIFIED"
            )
    if require_complete and counts["PASS"] != len(expected):
        problems.append("incomplete baseline; do not publish partial performance history")
    return {
        "schema": "benchmark-outcome-evidence-v1",
        "provenance": {
            "github_sha": os.getenv("GITHUB_SHA"),
            "checkout_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() if os.getenv("GITHUB_SHA") else None,
            "runner_os": os.getenv("RUNNER_OS"),
            "runner_arch": os.getenv("RUNNER_ARCH"),
            "runner_image": os.getenv("ImageOS"),
            "runner_image_version": os.getenv("ImageVersion"),
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "expected": len(expected),
        "observed": len(actual),
        "counts": counts,
        "by_cohort": by_group,
        "advisories": advisories,
        "missing": missing,
        "unexpected": unexpected,
        "distance_certificate_errors": distance_certificate_errors,
        "distance_certificates_verified": len(distance_certificates_verified),
        "status": "BLOCKED" if problems else (
            "INCONCLUSIVE_RESOURCE" if counts["INCONCLUSIVE_RESOURCE"] else
            "PARTIAL_SKIP" if counts["SKIP"] else
            "COMPLETE"),
        "problems": problems,
        "ganak_distribution": distribution_status,
        "interpretation": (
            "PASS follows the configured verifier tolerance, not necessarily strict "
            "mathematical identity. A certified projective-distance upper bound "
            "within the SAME distance tolerance is ordinary PASS. Source SHA and "
            "proof provenance authenticate the evidence, not a second numerical "
            "threshold. Definitive failure and missing/corrupt JUnit evidence "
            "block correctness; skipped or resource-inconclusive observations "
            "remain UNVERIFIED and never count as PASS."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=ROOT / "test/_benchmark_cases.py")
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--require-ganak-distribution", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = audit(args.junit, args.catalog, require_complete=args.require_complete,
                       require_ganak_distribution=args.require_ganak_distribution)
    except (OSError, ET.ParseError, ValueError, SyntaxError, KeyError) as exc:
        report = {"schema": "benchmark-outcome-evidence-v1", "status": "BLOCKED",
                  "problems": [f"could not validate JUnit evidence: {exc}"],
                  "expected": 32, "counts": {}}
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.markdown:
        counts = report.get("counts", {})
        lines = ["### Benchmark outcome coverage", "",
                 f"**{report['status']}** — {counts.get('PASS', 0)}/{report['expected']} completed; "
                 f"{counts.get('INCONCLUSIVE_RESOURCE', 0)} resource-inconclusive; "
                 f"{counts.get('SKIP', 0)} planned/other skipped; "
                 f"{report.get('distance_certificates_verified', 0)} "
                 "source-distance certificates supporting PASS.", "",
                 "PASS follows one projective-distance tolerance; proof provenance is reported separately."]
        if report.get("problems"):
            lines.extend(["", "Coverage blockers:"] + [f"- {p}" for p in report["problems"]])
        if report.get("advisories"):
            lines.extend(["", "Non-blocking coverage advisories:"] +
                         [f"- {p}" for p in report["advisories"]])
        args.markdown.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in ("status", "expected", "counts", "problems")}, sort_keys=True))
    return 1 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
