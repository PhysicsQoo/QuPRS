"""Same-runner native screening; not a CodSpeed Simulation timing substitute."""
import hashlib
import json
import os
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "test"))
from _benchmark_cases import FEYNMAN_CASES
from test_Feynman import generate_test

OUT = Path(os.environ["QUPRS_PAIR_EVIDENCE"])
POSITIONS = ("A1", "B", "A2")


def dump(name, payload):
    (OUT / name).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def verdict(result):
    v = str(result.equivalent)
    assert v in {"equivalent", "equivalent*"}, v
    assert not bool(result.wmc_solver_invoked)
    return v


def verify_simulation():
    expected = None
    for position in POSITIONS:
        data = json.loads((OUT / f"simulation-{position}.json").read_text())
        rows = data["quprs_verification"]
        assert len(rows) == len(FEYNMAN_CASES), rows
        normalized = {}
        for uri, row in rows.items():
            assert f"position_{position}" in uri
            assert row["quprs_verdict"] in {"equivalent", "equivalent*"}
            assert row["quprs_completed_verification_sample"] is True
            assert row["quprs_solver_invoked"] is False
            normalized[uri.replace(f"position_{position}", "position_X")] = row
        if expected is None:
            expected = normalized
        else:
            assert expected == normalized, "A/B/A semantic or fixture mismatch"
    dump("simulation-semantic-receipt.json", {"positions": POSITIONS, "case_count": len(expected),
         "status": "PASS", "numeric_simulation_source": "CodSpeed service"})


def measure(position):
    assert position in POSITIONS
    import QuPRS._pathsum_rust as module
    digest = hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
    rows = {}
    for filename, strategy, switch in FEYNMAN_CASES:
        kw = dict(strategy=strategy, switch=switch, backend="rust")
        expected = verdict(generate_test(filename, **kw))
        durations = []
        for _ in range(21):
            start = time.perf_counter_ns()
            result = generate_test(filename, **kw)
            durations.append(time.perf_counter_ns() - start)
            assert verdict(result) == expected
        rows[filename] = {"verdict": expected, "median_ns": statistics.median(durations),
                          "raw_ns": durations}
    dump(f"native-{position}.json", {"position": position, "binary_sha256": digest,
         "max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "cases": rows})


def summarize():
    a1, b, a2 = (json.loads((OUT / f"native-{p}.json").read_text()) for p in POSITIONS)
    assert a1["binary_sha256"] == a2["binary_sha256"] != b["binary_sha256"]
    rows = {}
    for filename, *_ in FEYNMAN_CASES:
        x, y, z = (r["cases"][filename] for r in (a1, b, a2))
        assert x["verdict"] == y["verdict"] == z["verdict"]
        baseline = (x["median_ns"] + z["median_ns"]) / 2
        rows[filename] = {"A1_median_ns": x["median_ns"], "B_median_ns": y["median_ns"],
            "A2_median_ns": z["median_ns"], "B_over_A": y["median_ns"] / baseline,
            "A_repeat_drift": abs(x["median_ns"] - z["median_ns"]) / baseline}
    payload = {"status": "DIAGNOSTIC_ONLY", "native_cases": rows,
        "max_rss_kib": {r["position"]: r["max_rss_kib"] for r in (a1,b,a2)},
        "binary_sha256": {r["position"]:r["binary_sha256"] for r in (a1,b,a2)},
        "note": "Native single-host repeated E2E screening, not formal performance certification."}
    dump("native-summary.json", payload)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "measure":
        measure(sys.argv[2])
    elif command == "summarize":
        summarize()
    elif command == "verify-simulation":
        verify_simulation()
    else:
        raise SystemExit(2)
