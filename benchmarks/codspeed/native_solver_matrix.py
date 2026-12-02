"""Native Simulation qualification and audit. Python only orchestrates; never measured.

Solver-inclusive native verifier and solver-only direct binaries use separate
identities. GPMC and RaWMoCS read identical CNF bytes. Ganak reads a syntax-only
translation, preserving literal weights exactly but not claiming matched
working/print precision. Ganak production E2E is an untimed semantic witness:
the instrumented cold verifier exceeded its bounded timeout (run 46267918126).
Direct counter timings are explicit extended diagnostics only. Routine and
bounded fairness lanes retain the untimed count/print parity evidence.
CPU attribution still requires CodSpeed process/flamegraph readback.
"""
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".native-solver-simulation"
BIN = ROOT / "rust/target/release/examples/codspeed_solver_native"
GPMC = Path(os.environ["QUPRS_GPMC_PATH"]).resolve()
EXTENDED = os.environ.get("QUPRS_RAWMOCS_MATRIX_EXTENDED") == "1"
PIN = json.loads((ROOT / "scripts/web/rawmocs-release.json").read_text())
QASM = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n'
ARMS = ("gpmc", "rawmocs")
sys.path.insert(0, str(ROOT))
from benchmarks.codspeed.case_registry import (
    RAWMOCS_MATRIX_SHORT, RAWMOCS_MATRIX_LONG, RAWMOCS_GROVER2_CASE, RAWMOCS_GROVER2_INPUTS,
)
from benchmarks.codspeed.printed_count_contract import compare_print_intervals

CASES = RAWMOCS_MATRIX_SHORT + RAWMOCS_MATRIX_LONG if EXTENDED else RAWMOCS_MATRIX_SHORT
# Start with the two historically admitted source/precision-limit cases.
GANAK_CASES = {"vqe4", "grover4"}
FAIRNESS = os.environ.get("QUPRS_CODSPEED_FAIRNESS_PILOT") == "1"
if FAIRNESS:
    assert not EXTENDED, "Fairness and extended solver-only timing are exclusive"
    CASES += (RAWMOCS_GROVER2_CASE,)
GANAK_TIMED_CONTROLS = {"t1_neq", "hh1_eq"} if FAIRNESS else set()
GANAK = Path(os.environ["QUPRS_GANAK_PATH"]).resolve()



def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run([str(x) for x in cmd], check=True, text=True,
                          capture_output=True, timeout=150 if EXTENDED else 45, **kw).stdout


def executable(path, body):
    path.write_text("#!/bin/bash\nset -euo pipefail\n" + body + "\n")
    path.chmod(0o755)


def fixture(case):
    name, filename, _, reverse, _, _ = case
    if filename is None:
        left, right = OUT / f"{name}-lhs.qasm", OUT / f"{name}-rhs.qasm"
        if name == "grover2":
            lhs, rhs = RAWMOCS_GROVER2_INPUTS
            left.write_text(lhs)
            right.write_text(rhs)
        else:
            left.write_text(QASM + ("t q[0];\n" if name == "t1_neq" else "h q[0];\nh q[0];\n"))
            right.write_text(QASM)
    else:
        root = ROOT / "benchmarks/MQTBench"
        left, right = root / filename, root / "h,ry,rz,cx" / filename
    return (right, left) if reverse else (left, right)


def verify_marker(stdout, solver):
    rows = [line.split() for line in stdout.splitlines() if line.startswith("NATIVE_VERIFY ")]
    assert len(rows) == 1 and rows[0][1] == solver and rows[0][-1] == "true", rows
    return rows[0][2]


def count_marker(stdout, solver, path, *, include_interval=False):
    if solver in {"gpmc", "ganak"}:
        stdout = run([BIN, f"parse-{solver}", path])
    rows = [line.split() for line in stdout.splitlines() if line.startswith("NATIVE_COUNT ")]
    assert len(rows) == 1 and len(rows[0]) == 3, rows
    values = [str(Fraction(x)) for x in rows[0][1:]]
    if not include_interval:
        return values
    assert solver in {"gpmc", "ganak"}
    widths = [line.split() for line in stdout.splitlines() if line.startswith("NATIVE_PRINT_INTERVAL ")]
    assert len(widths) == 1 and len(widths[0]) == 3, widths
    return {"values": values, "half_units": [str(Fraction(x)) for x in widths[0][1:]]}


def parity(g, r):
    g, r = [Fraction(x) for x in g], [Fraction(x) for x in r]
    scale = max(Fraction(1), *(abs(x) for x in g+r))
    assert max(abs(a-b) for a,b in zip(g,r)) <= scale / 10**24, (g,r)


def ganak_dialect(source, target):
    """Preserve clauses, literal IDs and exact decimal values; syntax only."""
    lines = []
    weights = 0
    for line in source.read_text().splitlines(keepends=True):
        if line.startswith("c p weight "):
            parts = line.split()
            assert len(parts) == 7 and parts[-1] == "0", line
            _, _, _, literal, real, imag, _ = parts
            int(literal)
            re, im = Fraction(real), Fraction(imag)
            # Do not pass through binary float; retain decimal token spelling.
            imag_abs = imag.lstrip("+-")
            assert Fraction(imag_abs) == abs(im)
            sign = "-" if im < 0 else "+"
            assert Fraction(real) == re
            lines.append(f"c p weight {literal} {real} {sign} {imag_abs}i 0\n")
            weights += 1
        else:
            lines.append(line)
    assert weights > 0
    target.write_text("".join(lines))
    return weights


def ganak_resolution(stdout):
    prefix = "NATIVE_GANAK_RESOLUTION "
    rows = [line[len(prefix):] for line in stdout.splitlines() if line.startswith(prefix)]
    assert len(rows) == 1 and rows[0] in {"PASS", "EXTERNAL_GANAK_PRINT_LIMITATION"}
    return rows[0]


def register(config, label, cmd):
    output = OUT / f"{label}.simulation.stdout"
    wrapper = OUT / f"{label}.sh"
    # The shell only redirects and execs. It never copies CNF or launches Python.
    executable(wrapper, "exec " + shlex.join(map(str,cmd)) + " > " + shlex.quote(str(output)))
    config.extend([f"  - name: {json.dumps('native_solver_v1/'+label)}",
                   f"    exec: {json.dumps('./'+str(wrapper.relative_to(ROOT)))}"])


def prepare():
    OUT.mkdir(exist_ok=False)
    report = {"status":"PREPARING", "sha":os.environ["HEAD_SHA"],
              "rawmocs_version":PIN["version"], "rawmocs_revision":PIN["revision"],
              "gpmc_sha256":digest(GPMC), "native_binary_sha256":digest(BIN),
              "ganak_sha256":digest(GANAK), "ganak_version":"2.8.0",
              "ganak_solver_only_scope":"same_exact_decimal_weights_distinct_dialect_and_precision",
              "solver_only_measured":EXTENDED,
              "ganak_printed_count_contract":"componentwise_print_interval_overlap_v1",
              "ganak_e2e_measurement":"UNTIMED_SEMANTIC_ONLY",
              "ganak_timed_controls":sorted(GANAK_TIMED_CONTROLS),
              "fairness_api_extra_cases":["grover2"] if FAIRNESS else [],
              "ganak_e2e_exclusion_reason":"instrumented_cold_verifier_timeout_46267918126",
              "requested_digits":30, "rawmocs_working_bits":100,
              "simulation_track_subprocess":True,
              "child_cpu_attribution":"PENDING_CODSPEED_PROCESS_READBACK",
              "cases":{}}
    config = ["options:", '  max-time: "5s"', "benchmarks:"]
    for case in CASES:
        name, _, strategy, _, method, expected = case
        left, right = fixture(case)
        row = {"source":[str(left),str(right)], "source_sha256":[digest(left),digest(right)],
               "strategy":strategy,"method":method,"expected":expected,"verdicts":{}}
        report["cases"][name] = row
        cnf = OUT / f"{name}.cnf"
        capture = OUT / f"{name}.capture.sh"
        # Untimed capture of the exact production GPMC input. No capture wrapper
        # is present in either measured E2E arm or in either solver-only arm.
        executable(capture, 'test ! -e '+shlex.quote(str(cnf))+
                   '\ncp -- "${@: -1}" '+shlex.quote(str(cnf))+
                   '\nexec '+shlex.quote(str(GPMC))+' "$@"')
        for solver in ARMS:
            cmd = [BIN,"verify",solver,method,strategy,left,right,expected]
            env = os.environ.copy()
            if solver == "gpmc":
                env["QUPRS_GPMC_PATH"] = str(capture)
            stdout = run(cmd,env=env)
            row["verdicts"][solver] = verify_marker(stdout,solver)
            register(config,f"e2e-{name}-{solver}",cmd)
        assert row["verdicts"]["gpmc"] == row["verdicts"]["rawmocs"], row
        assert cnf.is_file() and cnf.stat().st_size > 0
        row["cnf_sha256"] = digest(cnf)
        # Only genuine residual MQT CNFs enter the solver-only comparison.
        # E2E retains the two small independently known semantic controls.
        if method == "hybrid":
            counts = {}
            for solver in ARMS:
                cmd = [GPMC,"-mode=1","-prec=30",cnf] if solver=="gpmc" else [BIN,"rawmocs-count",cnf]
                output = OUT/f"count-{name}-{solver}.preflight.stdout"
                stdout = run(cmd)
                output.write_text(stdout)
                if solver == "gpmc" and name in GANAK_CASES:
                    row["gpmc_printed_count"] = count_marker(stdout,solver,output,include_interval=True)
                    counts[solver] = row["gpmc_printed_count"]["values"]
                else:
                    counts[solver] = count_marker(stdout,solver,output)
                if EXTENDED:
                    register(config,f"count-{name}-{solver}",cmd)
            parity(counts["gpmc"],counts["rawmocs"])
            row["counts"] = counts
        if name in GANAK_TIMED_CONTROLS:
            cmd = [BIN,"verify","ganak",method,strategy,left,right,expected]
            stdout = run(cmd)
            row["verdicts"]["ganak"] = verify_marker(stdout,"ganak")
            assert row["verdicts"]["ganak"] == row["verdicts"]["gpmc"]
            row["ganak_resolution"] = ganak_resolution(stdout)
            assert row["ganak_resolution"] == "PASS"
            row["ganak_e2e_scope"] = "TIMED_CONTROL_PILOT"
            register(config,f"e2e-{name}-ganak-fair-v1",cmd)
        if name in GANAK_CASES:
            cmd = [BIN,"verify","ganak",method,strategy,left,right,"ganak-source-positive"]
            stdout = run(cmd)
            witness = OUT/f"e2e-{name}-ganak.preflight.stdout"
            witness.write_text(stdout)
            row["verdicts"]["ganak"] = verify_marker(stdout,"ganak")
            row["ganak_resolution"] = ganak_resolution(stdout)
            row["ganak_e2e_scope"] = "UNTIMED_SEMANTIC_ONLY"
            row["ganak_e2e_witness_sha256"] = digest(witness)
            translated = OUT/f"{name}.ganak.cnf"
            row["ganak_weight_records"] = ganak_dialect(cnf,translated)
            row["ganak_cnf_sha256"] = digest(translated)
            cmd = [GANAK,"--mode=6",translated]
            output = OUT/f"count-dialect-{name}-ganak.preflight.stdout"
            output.write_text(run(cmd))
            row["ganak_printed_count"] = count_marker(output.read_text(),"ganak",output,include_interval=True)
            row["ganak_count"] = row["ganak_printed_count"]["values"]
            row["ganak_print_diagnostic"] = compare_print_intervals(row["gpmc_printed_count"],row["ganak_printed_count"])
            print("GANAK_PRINT_INTERVAL", name, json.dumps(row["ganak_print_diagnostic"]), flush=True)
            if EXTENDED:
                register(config,f"count-dialect-{name}-ganak",cmd)
    report["status"] = "PREFLIGHT_PASS"
    (ROOT/"codspeed-native.generated.yml").write_text("\n".join(config)+"\n")
    (OUT/"evidence.json").write_text(json.dumps(report,indent=2)+"\n")
    print("NATIVE_SIMULATION_PREFLIGHT_PASS", len(report["cases"]))


def audit():
    path=OUT/"evidence.json"
    report=json.loads(path.read_text())
    assert report["status"]=="PREFLIGHT_PASS" and report["sha"]==os.environ["HEAD_SHA"]
    assert report["native_binary_sha256"]==digest(BIN) and report["gpmc_sha256"]==digest(GPMC)
    assert report["ganak_sha256"]==digest(GANAK)
    assert report["solver_only_measured"] is EXTENDED
    count=0
    solver_only_count=0
    for name,row in report["cases"].items():
        assert [digest(Path(p)) for p in row["source"]]==row["source_sha256"]
        assert digest(OUT/f"{name}.cnf")==row["cnf_sha256"]
        for solver in ARMS:
            p=OUT/f"e2e-{name}-{solver}.simulation.stdout"
            assert verify_marker(p.read_text(),solver)==row["verdicts"][solver]
            count+=1
            if "counts" in row:
                measured=OUT/f"count-{name}-{solver}.simulation.stdout"
                assert measured.is_file() is EXTENDED, measured
                p=measured if EXTENDED else OUT/f"count-{name}-{solver}.preflight.stdout"
                if solver == "gpmc" and name in GANAK_CASES:
                    printed = count_marker(p.read_text(),solver,p,include_interval=True)
                    assert printed == row["gpmc_printed_count"]
                    assert printed["values"] == row["counts"][solver]
                else:
                    assert count_marker(p.read_text(),solver,p)==row["counts"][solver]
                solver_only_count += int(EXTENDED)
        if name in GANAK_TIMED_CONTROLS:
            p=OUT/f"e2e-{name}-ganak-fair-v1.simulation.stdout"
            assert row["ganak_e2e_scope"] == "TIMED_CONTROL_PILOT"
            assert verify_marker(p.read_text(),"ganak") == row["verdicts"]["ganak"]
            assert row["verdicts"]["ganak"] == row["verdicts"]["gpmc"] == row["verdicts"]["rawmocs"]
            assert ganak_resolution(p.read_text()) == row["ganak_resolution"] == "PASS"
            count += 1
        if name in GANAK_CASES:
            p=OUT/f"e2e-{name}-ganak.preflight.stdout"
            assert row["ganak_e2e_scope"] == "UNTIMED_SEMANTIC_ONLY"
            assert digest(p) == row["ganak_e2e_witness_sha256"]
            assert not (OUT/f"e2e-{name}-ganak.simulation.stdout").exists()
            stdout=p.read_text()
            assert verify_marker(stdout,"ganak")==row["verdicts"]["ganak"]
            assert ganak_resolution(stdout)==row["ganak_resolution"]
            measured=OUT/f"count-dialect-{name}-ganak.simulation.stdout"
            assert measured.is_file() is EXTENDED, measured
            p=measured if EXTENDED else OUT/f"count-dialect-{name}-ganak.preflight.stdout"
            assert digest(OUT/f"{name}.ganak.cnf")==row["ganak_cnf_sha256"]
            printed = count_marker(p.read_text(),"ganak",p,include_interval=True)
            assert printed == row["ganak_printed_count"]
            assert compare_print_intervals(row["gpmc_printed_count"],printed) == row["ganak_print_diagnostic"]
            solver_only_count += int(EXTENDED)
    assert report["ganak_timed_controls"] == sorted(GANAK_TIMED_CONTROLS)
    assert report["fairness_api_extra_cases"] == (["grover2"] if FAIRNESS else [])
    assert count == 2 * len(CASES) + len(GANAK_TIMED_CONTROLS), count
    assert solver_only_count == (10 if EXTENDED else 0), solver_only_count
    report.update(status="NATIVE_SIMULATION_OUTPUT_PARITY_PASS",
                  completed_output_count=count + solver_only_count,
                  e2e_output_count=count, solver_only_output_count=solver_only_count,
                  codspeed_run_id=os.environ.get("CODSPEED_RUN_ID") or None)
    path.write_text(json.dumps(report,indent=2)+"\n")
    print("NATIVE_SIMULATION_OUTPUT_PARITY_PASS", count + solver_only_count)


if __name__=="__main__":
    assert sys.argv[1:] in (["prepare"],["audit"])
    (prepare if sys.argv[1]=="prepare" else audit)()
