"""New measurement identities for external-process coverage; never replace legacy host-only data."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[2]
PILOT = os.getenv("QUPRS_SUBPROCESS_COVERAGE_PILOT") == "1"
pytestmark = pytest.mark.skipif(not PILOT, reason="explicit coverage pilot only")

def child_run(iterations):
    return int(subprocess.check_output([os.environ["QUPRS_COVERAGE_CHILD"], str(iterations)], timeout=60, text=True))

@pytest.mark.parametrize("work", [1000, 1000000], ids=["small", "large"])
@pytest.mark.parametrize("tracking", ["off", "on"])
def test_child_coverage(benchmark, work, tracking):
    if tracking != os.environ["QUPRS_COVERAGE_TRACKING"]:
        pytest.skip("other measurement scope")
    observed = benchmark(child_run, work)
    # Independent untimed reference; unsigned 64-bit wraparound.
    x = 0x123456789abcdef
    mask = (1 << 64) - 1
    for _ in range(work):
        x ^= (x << 13) & mask
        x ^= x >> 7
        x ^= (x << 17) & mask
    assert observed == x
    print("SUBPROCESS_CHILD_WITNESS", json.dumps(dict(tracking=tracking,work=work,result=observed)),flush=True)

@pytest.mark.parametrize("backend", ["python","rust"])
@pytest.mark.parametrize("solver", ["gpmc","ganak"])
def test_solver_inclusive_vqe4(benchmark, backend, solver):
    from QuPRS import check_equivalence
    from qiskit import qasm2
    from qiskit.quantum_info import Operator
    import numpy as np
    name = "vqe_nativegates_ibm_qiskit_opt0_4.qasm"
    folder = ROOT/"benchmarks/MQTBench"
    left, right = folder/name, folder/"h,ry,rz,cx"/name
    a,b=Operator(qasm2.load(str(left))).data,Operator(qasm2.load(str(right))).data
    overlap=np.vdot(a,b)
    assert abs(overlap)>0
    oracle=float(np.max(np.abs(b-overlap/abs(overlap)*a)))
    assert oracle<1e-10
    result=benchmark(check_equivalence,str(left),str(right),method="hybrid",strategy="proportional",tool_name=solver,backend=backend,timeout=120)
    status=str(result.equivalent)
    assert result.wmc_solver_invoked is True
    resolution=getattr(result,"wmc_print_resolution_distance",None)
    limited=solver=="ganak" and status=="not_equivalent" and resolution is not None and resolution>result.approximate_distance_tolerance
    assert status in {"equivalent","equivalent*"} or limited, repr(result)
    row=dict(backend=backend,solver=solver,verdict=status,scientific_status="KNOWN_EXTERNAL_SOLVER_LIMITATION" if limited else "EQ_OBSERVED",solver_invoked=True,oracle_max_error=oracle,source_sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (left,right)])
    benchmark.extra_info.update(row)
    print("SUBPROCESS_SOLVER_WITNESS",json.dumps(row),flush=True)
