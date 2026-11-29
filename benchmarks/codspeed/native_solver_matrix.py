"""Native Simulation qualification and audit. Python only orchestrates; never measured.

Solver-inclusive native verifier and solver-only direct binaries use separate
identities. Both solver-only arms read the exact GPMC-produced weighted CNF.
The simulation runner must separately prove child CPU attribution via CodSpeed
process/flamegraph readback before any historical WallTime job is retired.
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
CASES = [
    ("t1_neq", None, "Difference", False, "wmc_only", "not_equivalent"),
    ("hh1_eq", None, "Difference", False, "wmc_only", "equivalent"),
    ("vqe4", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False, "hybrid", "positive"),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True, "hybrid", "positive"),
]
if EXTENDED:
    CASES += [
        ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False, "hybrid", "positive"),
        ("qft16", "qft_nativegates_ibm_qiskit_opt0_16.qasm", "proportional", True, "hybrid", "positive"),
    ]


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


def count_marker(stdout, solver, path):
    if solver == "gpmc":
        stdout = run([BIN, "parse-gpmc", path])
    rows = [line.split() for line in stdout.splitlines() if line.startswith("NATIVE_COUNT ")]
    assert len(rows) == 1 and len(rows[0]) == 3, rows
    return [str(Fraction(x)) for x in rows[0][1:]]


def parity(g, r):
    g, r = [Fraction(x) for x in g], [Fraction(x) for x in r]
    scale = max(Fraction(1), *(abs(x) for x in g+r))
    assert max(abs(a-b) for a,b in zip(g,r)) <= scale / 10**24, (g,r)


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
                counts[solver] = count_marker(stdout,solver,output)
                register(config,f"count-{name}-{solver}",cmd)
            parity(counts["gpmc"],counts["rawmocs"])
            row["counts"] = counts
    report["status"] = "PREFLIGHT_PASS"
    (ROOT/"codspeed-native.generated.yml").write_text("\n".join(config)+"\n")
    (OUT/"evidence.json").write_text(json.dumps(report,indent=2)+"\n")
    print("NATIVE_SIMULATION_PREFLIGHT_PASS", len(report["cases"]))


def audit():
    path=OUT/"evidence.json"
    report=json.loads(path.read_text())
    assert report["status"]=="PREFLIGHT_PASS" and report["sha"]==os.environ["HEAD_SHA"]
    assert report["native_binary_sha256"]==digest(BIN) and report["gpmc_sha256"]==digest(GPMC)
    count=0
    for name,row in report["cases"].items():
        assert [digest(Path(p)) for p in row["source"]]==row["source_sha256"]
        assert digest(OUT/f"{name}.cnf")==row["cnf_sha256"]
        for solver in ARMS:
            p=OUT/f"e2e-{name}-{solver}.simulation.stdout"
            assert verify_marker(p.read_text(),solver)==row["verdicts"][solver]
            count+=1
            if "counts" in row:
                p=OUT/f"count-{name}-{solver}.simulation.stdout"
                assert count_marker(p.read_text(),solver,p)==row["counts"][solver]
                count+=1
    assert count == (20 if EXTENDED else 12), count
    report.update(status="NATIVE_SIMULATION_OUTPUT_PARITY_PASS",
                  completed_output_count=count,
                  codspeed_run_id=os.environ.get("CODSPEED_RUN_ID") or None)
    path.write_text(json.dumps(report,indent=2)+"\n")
    print("NATIVE_SIMULATION_OUTPUT_PARITY_PASS", count)


if __name__=="__main__":
    assert sys.argv[1:] in (["prepare"],["audit"])
    (prepare if sys.argv[1]=="prepare" else audit)()
