"""Experiment-only corpus screen and qualifying CodSpeed exec configuration."""
from __future__ import annotations
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "test"))
from _benchmark_cases import FEYNMAN_CASES, MQT_CASES
from benchmarks.codspeed.simulation_addon import QASM261_CASES, OPTIMIZED_EQ_CASE_IDS, OPTIMIZED_CORPUS

OUT = Path("dag-corpus-evidence")
CONFIG = Path("dag-corpus.generated.yml")
BIN = "dag-corpus-bin/dag_corpus_hybrid"
ARM = tuple(itertools.product(("gpmc", "rawmocs"), ("flat", "factored")))
SOLVED = {"equivalent", "equivalent*", "not_equivalent"}
CHECK = re.compile(r"DAG_CHECK (\S+) solver_invoked=(true|false)")
ROUTE = re.compile(r"DAG_ROUTE applied=(true|false) terms=(\d+) weights=(\d+)")
SOURCE_SHA = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_manifest():
    canonical = {n: (s, r) for n, s, r in (*MQT_CASES, *FEYNMAN_CASES)}
    mqt = Path("benchmarks/MQTBench")
    feynman = Path("benchmarks/Feynman")
    roots = {
        mqt: ("h,ry,rz,cx", "Random_Rotation", "Random_Pauli",
              "qiskit-2.6.1-opt0/h,ry,rz,cx", "qiskit-2.6.1-opt0/Random_Rotation",
              f"{OPTIMIZED_CORPUS}/u3,cx"),
        feynman: ("h,y,z,t,tdg,cx",),
    }
    cases = {}
    unmatched = []
    canonical_pairs = {}
    for name, strategy, reverse in MQT_CASES:
        canonical_pairs[(mqt / name, mqt / "h,ry,rz,cx" / name)] = (strategy, reverse)
    for name, strategy, reverse in FEYNMAN_CASES:
        canonical_pairs[(feynman / name, feynman / "h,y,z,t,tdg,cx" / name)] = (strategy, reverse)
    for code, name, strategy, reverse in QASM261_CASES:
        variant = f"{OPTIMIZED_CORPUS}/u3,cx" if code in OPTIMIZED_EQ_CASE_IDS else "h,ry,rz,cx"
        canonical_pairs[(mqt / name, mqt / variant / name)] = (strategy, reverse)

    def include(a, b, strategy, reverse, expected, label):
        if reverse:
            a, b = b, a
        hs = (digest(a), digest(b))
        key = (*hs, strategy)
        if key not in cases:
            case_id = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]
            cases[key] = dict(id=case_id, input_sha=hs, inputs=[str(a), str(b)],
                              strategy=strategy, labels=[], expected=expected)
        c = cases[key]
        assert expected is None or c["expected"] in (None, expected)
        c["expected"] = c["expected"] or expected
        c["labels"].append(label)

    for root, variants in roots.items():
        for variant in variants:
            for b in sorted((root / variant).glob("*.qasm")):
                a = root / b.name
                if not a.exists():
                    unmatched.append(str(b))
                    continue
                pair = (a, b)
                strategy, reverse = canonical_pairs.get(pair, canonical.get(a.name, ("proportional", False)))
                # An arbitrary perturbation filename is not an independent proof of NEQ.
                include(a, b, strategy, reverse, "eq" if pair in canonical_pairs else None, str(b))
    assert all(a.is_file() and b.is_file() for a, b in canonical_pairs)
    pinned = Path("benchmarks/codspeed/dag_qwalk")
    include(pinned / "left.qasm", pinned / "right.qasm", "proportional", False, "neq",
            "qwalk5-fixed-E1b-negative")
    return sorted(cases.values(), key=lambda x: x["id"]), unmatched


def one(case, tool, requested):
    argv = [BIN, tool, case["strategy"], *case["inputs"], "12"]
    env = dict(os.environ, DAG_PREFLIGHT="1", QUPRS_RESEARCH_ENCODER=requested)
    with subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, start_new_session=True) as p:
        try:
            stdout, _ = p.communicate(timeout=16)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            stdout, _ = p.communicate()
            rc = "watchdog_timeout"
    marker = CHECK.search(stdout)
    route = ROUTE.search(stdout)
    status = marker[1] if marker else str(rc if isinstance(rc, str) else "execution_error")
    return dict(solver=tool, requested=requested, rc=rc, status=status,
                solver_invoked=bool(marker and marker[2] == "true"),
                encoder=("factored" if route[1] == "true" else "flat") if route else "not_observed",
                residual_terms=int(route[2]) if route else None,
                weight_count=int(route[3]) if route else None, log=stdout[-2500:])


def prepare(idx, shards):
    OUT.mkdir(exist_ok=True)
    cases, unmatched = make_manifest()
    if len(sys.argv) > 4 and sys.argv[4] == "list":
        print(json.dumps(dict(cases=len(cases), arms=len(cases)*len(ARM), unmatched=len(unmatched))))
        return
    rows = []
    config = ["options:", '  max-time: "5s"', "benchmarks:"]
    with (OUT / "preflight.jsonl").open("w") as log:
        for case in cases[idx::shards]:
            arms = [one(case, tool, arm) for tool, arm in ARM]
            row = dict(**case, arms=arms)
            rows.append(row)
            log.write(json.dumps(row) + "\n"); log.flush()
            for flat, factored in zip(arms[::2], arms[1::2]):
                if (flat["encoder"], factored["encoder"]) != ("flat", "factored"):
                    continue
                if not (flat["solver_invoked"] and factored["solver_invoked"]):
                    continue
                verdicts = [p["status"].replace("equivalent*", "equivalent") for p in (flat, factored)]
                if verdicts[0] != verdicts[1] or verdicts[0] not in SOLVED:
                    continue
                expected = case["expected"]
                if expected and verdicts[0] != {"eq":"equivalent","neq":"not_equivalent"}[expected]:
                    continue
                for arm in (flat, factored):
                    label = f'{case["id"]}-{arm["solver"]}-{arm["requested"]}'
                    wrapper = OUT / f"{label}.sh"
                    target = OUT / f"{label}.measured.txt"
                    cmd = [BIN, arm["solver"], case["strategy"], *case["inputs"], "180"]
                    wrapper.write_text("#!/bin/sh\n"
                        + f'export QUPRS_RESEARCH_ENCODER={arm["requested"]} DAG_EXPECT_ACTUAL={arm["requested"]}\n'
                        + "exec " + shlex.join(cmd) + " > " + shlex.quote(str(target)) + " 2>&1\n")
                    wrapper.chmod(0o755)
                    config.extend([f"  - name: {json.dumps('dag-corpus-hybrid/'+label)}",
                                   f"    exec: {json.dumps('./'+str(wrapper))}"])
            print(case["id"], *(f'{a["solver"]}/{a["requested"]}:{a["status"]}/{a["encoder"]}' for a in arms),flush=True)
    summary = dict(source_sha=SOURCE_SHA, corpus_pairs=len(cases), matrix_arms=len(cases)*4,
                   input_aliases=sum(len(c["labels"]) for c in cases),
                   unmatched_variant_paths=unmatched, shard=idx, shards=shards,
                   observed_pairs=len(rows), qualified_simulation_arms=(len(config)-3)//2)
    (OUT/"coverage.json").write_text(json.dumps(summary,indent=2)+"\n")
    if len(config)>3:
        CONFIG.write_text("\n".join(config)+"\n")
        (OUT/"exec.yml").write_text(CONFIG.read_text())


if __name__ == "__main__":
    prepare(int(sys.argv[1]), int(sys.argv[2]))
