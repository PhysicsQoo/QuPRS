"""Prepare or verify a small, paired QuPRS QASM-to-verdict benchmark.

From the repo root, build the research example with
`cargo build --locked --release --manifest-path rust/Cargo.toml -p quprs
--example dag_corpus_hybrid --features research-factored-e2e,rawmocs-native`
using QUPRS_SOLVER_PROVISION=external and an unchanged GPMC executable.

Run: python benchmarks/codspeed/dag_qwalk/bounded_wstate.py prepare OUTPUT \
 --binary rust/target/release/examples/dag_corpus_hybrid --gpmc /path/to/gpmc
Execute the four generated wrappers serially (Linux GNU timeout), then run
`bounded_wstate.py verify OUTPUT`. To profile separately, prepare a separate
OUTPUT with --mode simulation, then run each wrapper through CodSpeed
Simulation with subprocess tracking enabled for GPMC. Use CodSpeed's saved
tool/runtime versions and profiles alongside the manifest. Instrumented
budgets are not evidence of native six-second completion or wall time.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess

ARMS = (
    ("rawmocs", "flat"), ("rawmocs", "factored"),
    ("gpmc", "factored"), ("gpmc", "flat"),
)
FRONTEND = dict(
    INC="1", MUL="1", LIFT="1", LOCAL="1", NEIGHBORS="1", SPECTRUM="cost",
    CARD="both", ADMIT="1", QUPRS_RESEARCH_PHASE_MUL="0",
    QUPRS_SOLVER_PROVISION="external", QUPRS_RESEARCH_PROFILE="1",
)
UNSET = ("DAG_ROUTE_ONLY", "DAG_PREFLIGHT", "CORE", "DIRECT_UNARY",
         "GAUGE", "PAIR_CAP", "PARITY", "PARITY_FAST", "SAMPLE", "SHEAR")
VERDICT = "DAG_CHECK not_equivalent solver_invoked=true"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(args):
    binary, gpmc = (p.resolve(strict=True) for p in (args.binary, args.gpmc))
    if not all(os.access(p, os.X_OK) for p in (binary, gpmc)):
        raise SystemExit("both solver executables must be executable")
    root = Path(subprocess.check_output(
        ["git", "rev-parse", "--show-toplevel"], text=True
    ).strip())
    name = "wstate_nativegates_ibm_qiskit_opt0_8.qasm"
    directory = root / "benchmarks/MQTBench"
    inputs = (directory / name, directory / "Random_Rotation" / name)
    manifest = dict(
        source=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        inputs={str(p.relative_to(root)): digest(p) for p in inputs},
        verifier_sha256=digest(binary), gpmc_sha256=digest(gpmc),
        mode=args.mode, environment=platform.platform(), expected=VERDICT, runs=[],
    )
    internal, external = (6, 6) if args.mode == "native" else (40, 55)
    manifest.update(internal_s=internal, watchdog_s=external)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    for solver, arm in ARMS:
        sid = f"{solver}-{arm}"
        env = dict(FRONTEND, QUPRS_GPMC_PATH=str(gpmc),
                   QUPRS_RESEARCH_ENCODER=arm, DAG_EXPECT_ACTUAL=arm)
        cmd = ["timeout", "-k", ".2", str(external), "env"]
        cmd += [arg for key in UNSET for arg in ("-u", key)]
        cmd += [f"{k}={v}" for k, v in env.items()]
        cmd += [str(binary), solver, "proportional", *map(str, inputs), str(internal)]
        (out/f"{sid}.sh").write_text(
            "#!/bin/sh\nexec " + shlex.join(cmd)
            + " >" + shlex.quote(str(out/f"{sid}.out"))
            + " 2>" + shlex.quote(str(out/f"{sid}.err")) + "\n"
        )
        (out/f"{sid}.sh").chmod(0o755)
        manifest["runs"].append(dict(id=sid, solver=solver, encoder=arm, command=cmd))
    (out/"manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def verify(args):
    manifest = json.loads((args.out/"manifest.json").read_text())
    if manifest["expected"] != VERDICT or [
        (r["solver"], r["encoder"], r["id"]) for r in manifest["runs"]
    ] != [(s, a, f"{s}-{a}") for s, a in ARMS]:
        raise SystemExit("unexpected manifest or arms")
    for r in manifest["runs"]:
        stem = args.out/r["id"]
        verdict = stem.with_suffix(".out").read_text().strip()
        stderr = stem.with_suffix(".err").read_text()
        route = re.findall(r"^ENC_NS \d+ applied=(true|false)$", stderr, re.M)
        if verdict != VERDICT or route != [str(r["encoder"] == "factored").lower()]:
            raise SystemExit(f"{r['id']}: expected NEQ and actual {r['encoder']} route")
        print(f"{r['id']}: verified NEQ with actual {r['encoder']} encoder")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("out", type=Path)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--gpmc", type=Path, required=True)
    p.add_argument("--mode", choices=("native", "simulation"), default="native")
    v = sub.add_parser("verify")
    v.add_argument("out", type=Path)
    args = parser.parse_args()
    (prepare if args.command == "prepare" else verify)(args)


if __name__ == "__main__":
    main()
