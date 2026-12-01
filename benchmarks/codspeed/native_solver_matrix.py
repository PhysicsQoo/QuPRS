"""Native Simulation qualification and audit. Python only orchestrates; never measured.

Solver-inclusive native verifier and solver-only direct binaries use separate
identities. GPMC and RaWMoCS read identical CNF bytes. Ganak reads a syntax-only
translation, preserving literal weights exactly but not claiming matched
working/print precision. Ganak production E2E is an untimed semantic witness:
the instrumented cold verifier exceeded its bounded timeout (run 46267918126).
Direct-counter and duplicate hybrid diagnostics are explicit extended-mode only.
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
from benchmarks.codspeed.case_registry import RAWMOCS_MATRIX_SHORT, RAWMOCS_MATRIX_LONG
from benchmarks.codspeed.printed_count_contract import compare_print_intervals
from benchmarks.codspeed.reference_outcomes import GANAK_CONTROLS, classify, validate_row

CASES = RAWMOCS_MATRIX_SHORT + RAWMOCS_MATRIX_LONG if EXTENDED else RAWMOCS_MATRIX_SHORT
from benchmarks.codspeed.native_measurement_scope import (
    E2E_SCOPE, DIAGNOSTIC_SCOPE, labels, validate_inventory,
)
# Historic direct-count and hybrid diagnostics run only on explicit extended request.
GANAK_CASES = {"vqe4", "grover4"} if EXTENDED else set()
FAIRNESS = os.environ.get("QUPRS_CODSPEED_FAIRNESS_PILOT") == "1"
GANAK_TIMED_CONTROLS = GANAK_CONTROLS if FAIRNESS else set()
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


def reference_outcome(stdout, name, expected):
    verdict = verify_marker(stdout, "ganak")
    classification, comparable = classify(
        name, "ganak", expected, verdict, True, reference_scope=True)
    prefix = "NATIVE_GANAK_REFERENCE "
    markers = [line[len(prefix):] for line in stdout.splitlines() if line.startswith(prefix)]
    assert markers == [classification], markers
    return dict(case_id=name, solver="ganak", verdict=verdict, solver_invoked=True,
                classification=classification, performance_comparable=comparable)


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
              "measurement_scope": DIAGNOSTIC_SCOPE if EXTENDED else E2E_SCOPE,
              "measurement_labels": labels(extended=EXTENDED, fairness=FAIRNESS),
              "ganak_solver_only_scope":"same_exact_decimal_weights_distinct_dialect_and_precision" if EXTENDED else "NOT_REQUESTED",
              "ganak_printed_count_contract":"componentwise_print_interval_overlap_v1",
              "ganak_e2e_measurement":"UNTIMED_SEMANTIC_ONLY" if EXTENDED else "EXCLUDED_REFERENCE_SCOPE",
              "ganak_timed_controls":sorted(GANAK_TIMED_CONTROLS),
              "ganak_e2e_exclusion_reason":"instrumented_cold_verifier_timeout_46267918126" if EXTENDED else "bounded_reference_controls_only",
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
        if EXTENDED:
            executable(capture, 'test ! -e '+shlex.quote(str(cnf))+
                       '\ncp -- "${@: -1}" '+shlex.quote(str(cnf))+
                       '\nexec '+shlex.quote(str(GPMC))+' "$@"')
        for solver in ARMS:
            cmd = [BIN,"verify",solver,method,strategy,left,right,expected]
            env = os.environ.copy()
            if EXTENDED and solver == "gpmc":
                env["QUPRS_GPMC_PATH"] = str(capture)
            stdout = run(cmd,env=env)
            row["verdicts"][solver] = verify_marker(stdout,solver)
            register(config,f"e2e-{name}-{solver}",cmd)
        assert row["verdicts"]["gpmc"] == row["verdicts"]["rawmocs"], row
        if EXTENDED:
            assert cnf.is_file() and cnf.stat().st_size > 0
            row["cnf_sha256"] = digest(cnf)
        # Only genuine residual MQT CNFs enter the solver-only comparison.
        # E2E retains the two small independently known semantic controls.
        if EXTENDED and method == "hybrid":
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
                register(config,f"count-{name}-{solver}",cmd)
            parity(counts["gpmc"],counts["rawmocs"])
            row["counts"] = counts
        if name in GANAK_TIMED_CONTROLS:
            assert method == "wmc_only" and expected in {"equivalent", "not_equivalent"}
            reference_expected = "ganak-reference-eq" if expected == "equivalent" else "ganak-reference-neq"
            cmd = [BIN,"verify","ganak",method,strategy,left,right,reference_expected]
            stdout = run(cmd)
            witness = OUT/f"e2e-{name}-ganak-fair-v3.preflight.stdout"
            witness.write_text(stdout)
            row["ganak_reference_preflight"] = reference_outcome(stdout, name, expected)
            row["ganak_reference_preflight_sha256"] = digest(witness)
            row["ganak_e2e_scope"] = "TIMED_CONTROL_REFERENCE_V3"
            register(config,f"e2e-{name}-ganak-fair-v3",cmd)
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
            register(config,f"count-dialect-{name}-ganak",cmd)
    assert sorted(p.stem for p in OUT.glob("*.sh") if not p.name.endswith(".capture.sh")) == report["measurement_labels"]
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
    count=0
    for name,row in report["cases"].items():
        assert [digest(Path(p)) for p in row["source"]]==row["source_sha256"]
        if EXTENDED:
            assert digest(OUT/f"{name}.cnf")==row["cnf_sha256"]
        for solver in ARMS:
            p=OUT/f"e2e-{name}-{solver}.simulation.stdout"
            assert verify_marker(p.read_text(),solver)==row["verdicts"][solver]
            count+=1
            if "counts" in row:
                p=OUT/f"count-{name}-{solver}.simulation.stdout"
                if solver == "gpmc" and name in GANAK_CASES:
                    printed = count_marker(p.read_text(),solver,p,include_interval=True)
                    assert printed == row["gpmc_printed_count"]
                    assert printed["values"] == row["counts"][solver]
                else:
                    assert count_marker(p.read_text(),solver,p)==row["counts"][solver]
                count+=1
        if name in GANAK_TIMED_CONTROLS:
            p=OUT/f"e2e-{name}-ganak-fair-v3.simulation.stdout"
            witness=OUT/f"e2e-{name}-ganak-fair-v3.preflight.stdout"
            assert row["ganak_e2e_scope"] == "TIMED_CONTROL_REFERENCE_V3"
            assert digest(witness) == row["ganak_reference_preflight_sha256"]
            assert reference_outcome(witness.read_text(), name, row["expected"]) == row["ganak_reference_preflight"]
            reference = reference_outcome(p.read_text(), name, row["expected"])
            row["ganak_reference_measured"] = reference
            row["ganak_reference_measured_sha256"] = digest(p)
            row["verdicts"]["ganak"] = reference["verdict"]
            if validate_row(reference, row["expected"], reference_scope=True):
                assert reference["verdict"] == row["verdicts"]["gpmc"] == row["verdicts"]["rawmocs"]
            else:
                print("REFERENCE_CENSORED", "native", name, reference["classification"])
            count += 1
        if name in GANAK_CASES:
            p=OUT/f"e2e-{name}-ganak.preflight.stdout"
            assert row["ganak_e2e_scope"] == "UNTIMED_SEMANTIC_ONLY"
            assert digest(p) == row["ganak_e2e_witness_sha256"]
            assert not (OUT/f"e2e-{name}-ganak.simulation.stdout").exists()
            stdout=p.read_text()
            assert verify_marker(stdout,"ganak")==row["verdicts"]["ganak"]
            assert ganak_resolution(stdout)==row["ganak_resolution"]
            p=OUT/f"count-dialect-{name}-ganak.simulation.stdout"
            assert digest(OUT/f"{name}.ganak.cnf")==row["ganak_cnf_sha256"]
            printed = count_marker(p.read_text(),"ganak",p,include_interval=True)
            assert printed == row["ganak_printed_count"]
            assert compare_print_intervals(row["gpmc_printed_count"],printed) == row["ganak_print_diagnostic"]
            count+=1
    assert report["ganak_timed_controls"] == sorted(GANAK_TIMED_CONTROLS)
    expected = labels(extended=EXTENDED, fairness=FAIRNESS)
    assert count == len(expected), count
    assert sorted(p.name.removesuffix(".simulation.stdout") for p in OUT.glob("*.simulation.stdout")) == expected
    report.update(status="NATIVE_SIMULATION_OUTPUT_PARITY_PASS",
                  completed_output_count=count,
                  codspeed_run_id=os.environ.get("CODSPEED_RUN_ID") or None)
    validate_inventory(report, extended=EXTENDED, fairness=FAIRNESS)
    path.write_text(json.dumps(report,indent=2)+"\n")
    print("NATIVE_SIMULATION_OUTPUT_PARITY_PASS", count)


if __name__=="__main__":
    assert sys.argv[1:] in (["prepare"],["audit"])
    (prepare if sys.argv[1]=="prepare" else audit)()
