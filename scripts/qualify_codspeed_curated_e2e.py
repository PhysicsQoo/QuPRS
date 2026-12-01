#!/usr/bin/env python3
"""Bounded same-source E2E qualification. Native elapsed cost is screening only.

No automatic promotion, no new CI, no scientific certification from a
complex128 oracle. Larger independent source checks remain explicit HOLD.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.curated_qualification import OPTIONS, PRIMARY, SUITE, qualify
from benchmarks.codspeed.suite_compat import candidate_source_hashes, load_catalog, suite_spec_digest
from benchmarks.codspeed.qcec_source_oracle import evaluate as qcec_evaluate
from benchmarks.codspeed.curated_plan import validate_oracle

MARKER = "QUPRS_CURATED_QUALIFICATION "


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def catalog():
    return next(s for s in load_catalog()["suites"] if s["suite_id"] == SUITE)


def oracle(case, hashes):
    # Import only in the independent source check, not the measured region.
    import numpy as np
    import qiskit
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator
    paths = [ROOT / p for p in case["pair_paths"]]
    circuits = [QuantumCircuit.from_qasm_str(p.read_text()) for p in paths]
    widths = [c.num_qubits for c in circuits]
    base = dict(source_sha256=hashes, qubits=widths, qiskit_version=qiskit.__version__,
                certified_epsilon_distance=False)
    if widths[0] != widths[1]:
        return dict(base, status="SOURCE_WIDTH_MISMATCH")
    if widths[0] < 1:
        return dict(base, status="INDEPENDENT_ORACLE_REQUIRED")
    if widths[0] > 8:
        return qcec_evaluate(circuits, base)
    a, b = [np.asarray(Operator(c).data, dtype=np.complex128) for c in circuits]
    dimension = a.shape[0]
    overlap = np.vdot(a, b) / dimension
    phase = overlap / abs(overlap) if abs(overlap) else 0j
    residual = float(np.linalg.norm(b - phase * a, ord="fro") / np.sqrt(dimension))
    errors = [float(np.linalg.norm(u.conj().T @ u - np.eye(dimension), ord="fro")) for u in (a, b)]
    ok = residual < 1e-10 and max(errors) < 1e-10
    return dict(base, status="NUMERICAL_SOURCE_SANITY_PASS" if ok else "SOURCE_SANITY_FAIL",
                phase_corrected_frobenius_normalized=residual, unitarity_residuals=errors)


def worker(case, backend, solver, timeout):
    from QuPRS import check_equivalence
    paths = [ROOT / p for p in case["pair_paths"]]
    hashes = [sha(p) for p in paths]
    result = check_equivalence(*(str(p) for p in paths), backend=backend,
                               tool_name=solver, method=case["method"],
                               strategy=case["strategy"], timeout=timeout, **OPTIONS)
    if result.tool_name != solver:
        raise RuntimeError("verifier returned an unexpected solver identity")
    return dict(case_id=case["id"], backend=backend, solver=solver,
                source_sha256=hashes, method=case["method"], strategy=case["strategy"],
                verdict=str(result.equivalent), solver_invoked=result.wmc_solver_invoked,
                precision_reason=getattr(result, "wmc_precision_reason", None))


def observe(case, backend, solver, hashes, timeout, watchdog):
    base = dict(case_id=case["id"], backend=backend, solver=solver,
                source_sha256=hashes, method=case["method"], strategy=case["strategy"])
    command = [sys.executable, str(Path(__file__).resolve()), "--worker",
               "--case", case["id"], "--backend", backend, "--solver", solver,
               "--timeout", str(timeout)]
    start = time.monotonic()
    child = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        stdout, stderr = child.communicate(timeout=watchdog)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.communicate()
        return dict(base, status="WATCHDOG_TIMEOUT", elapsed_seconds=time.monotonic()-start)
    elapsed = time.monotonic()-start
    if child.returncode != 0:
        return dict(base, status="PROCESS_ERROR", exit_code=child.returncode,
                    diagnostic_tail=(stderr+"\n"+stdout)[-1000:], elapsed_seconds=elapsed)
    markers = [x[len(MARKER):] for x in stdout.splitlines() if x.startswith(MARKER)]
    if len(markers) != 1:
        return dict(base, status="MISSING_OR_DUPLICATE_RESULT", elapsed_seconds=elapsed)
    try:
        row = json.loads(markers[0])
    except json.JSONDecodeError:
        return dict(base, status="INVALID_RESULT", elapsed_seconds=elapsed)
    if not isinstance(row, dict) or any(row.get(k) != v for k, v in base.items()):
        return dict(base, status="RESULT_IDENTITY_MISMATCH", elapsed_seconds=elapsed)
    return dict(row, status="COMPLETED", elapsed_seconds=elapsed, exit_code=0)


def run(args):
    suite = catalog()
    actual = git("rev-parse", "HEAD")
    if args.sha != actual or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("qualification requires a clean tracked exact HEAD")
    if not 0 < args.timeout < args.watchdog or not 0 < args.max_seconds <= args.watchdog:
        raise ValueError("invalid timeout/watchdog/screening budget")
    if args.output.exists():
        raise FileExistsError("qualification receipt already exists")
    hashes = candidate_source_hashes(suite, ROOT)
    cases = [c for c in suite["candidates"] if not args.case or c["id"] == args.case]
    if not cases:
        raise ValueError("unknown case")
    # A same-job second backend can reuse the first backend\'s source-only
    # evidence. Never reuse solver observations or qualification decisions.
    prior = None
    if args.reuse_source_oracles:
        if args.case:
            raise ValueError("oracle reuse requires full candidate inventory")
        payload = args.reuse_source_oracles.read_bytes()
        doc = json.loads(payload)
        if (doc.get("schema") != "quprs-curated-e2e-qualification-v1"
                or doc.get("sha") != actual or doc.get("tree_sha") != git("rev-parse", "HEAD^{tree}")
                or doc.get("suite_id") != SUITE or doc.get("suite_spec_sha256") != suite_spec_digest(suite)
                or doc.get("backend") != "python" or args.backend != "rust"
                or doc.get("status") != "QUALIFICATION_RECORDED_NOT_PROMOTED"):
            raise ValueError("source oracle producer identity mismatch")
        prior = {r["case_id"]: r["oracle"] for r in doc["records"]}
        if len(prior) != len(doc["records"]) or set(prior) != set(hashes):
            raise ValueError("source oracle inventory mismatch")
        for case_id, independent in prior.items():
            validate_oracle(independent, hashes[case_id])
    records = []
    for case in cases:
        source = hashes[case["id"]]
        try:
            independent = prior[case["id"]] if prior is not None else oracle(case, source)
        except Exception as exc:
            independent = dict(status="SOURCE_ORACLE_ERROR", source_sha256=source,
                               diagnostic=type(exc).__name__ + ": " + str(exc)[:500])
        rows = [observe(case, args.backend, solver, source, args.timeout, args.watchdog)
                for solver in PRIMARY]
        decision = qualify(case, args.backend, source, rows, independent,
                           max_seconds=args.max_seconds)
        records.append(dict(case_id=case["id"], oracle=independent, observations=rows,
                            decision=decision))
        print(case["id"], args.backend, decision["status"], flush=True)
    receipt = dict(schema="quprs-curated-e2e-qualification-v1", sha=actual,
                   tree_sha=git("rev-parse", "HEAD^{tree}"), suite_id=SUITE,
                   suite_spec_sha256=suite_spec_digest(suite), backend=args.backend,
                   timeout_seconds=args.timeout, watchdog_seconds=args.watchdog,
                   screening_cap_seconds=args.max_seconds, options=OPTIONS,
                   status="QUALIFICATION_RECORDED_NOT_PROMOTED",
                   source_oracle_producer_sha256=(hashlib.sha256(payload).hexdigest() if prior is not None else None),
                   performance_certified=False, records=records)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write("\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sha")
    p.add_argument("--backend", required=True, choices=("python", "rust"))
    p.add_argument("--case")
    p.add_argument("--timeout", type=int, default=15)
    p.add_argument("--watchdog", type=int, default=24)
    p.add_argument("--max-seconds", type=float, default=5)
    p.add_argument("--output", type=Path)
    p.add_argument("--reuse-source-oracles", type=Path)
    p.add_argument("--worker", action="store_true")
    p.add_argument("--solver", choices=PRIMARY)
    args = p.parse_args()
    if args.worker:
        if not args.case or not args.solver:
            p.error("worker requires case and solver")
        case = next(c for c in catalog()["candidates"] if c["id"] == args.case)
        print(MARKER + json.dumps(worker(case, args.backend, args.solver, args.timeout)))
    else:
        if not args.sha or not args.output or args.solver:
            p.error("qualification requires exact --sha and --output; both primary arms")
        run(args)


if __name__ == "__main__":
    main()
