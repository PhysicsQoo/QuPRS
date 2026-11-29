"""P0: public Python Core uses the official RaWMoCS Python API, never CLI."""
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import pytest

from QuPRS import check_equivalence
from QuPRS.interface.ps2wmc import run_wmc
from QuPRS.utils import solver_adapter as sa
from QuPRS.utils.precision_count import rawmocs_count_from_result
from QuPRS.utils.solver_process import SolverTimeout

CNF = "p cnf 1 0\nc t wmc\nc p weight 1 0.5 0.25 0\nc p weight -1 0.5 -0.25 0\n"
QASM = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n'

def binary(n, exp=0):
    return SimpleNamespace(significand=str(n), exponent2=exp, precision_bits=100)

def result(real="1.00000000000000000000000000000", imag="0", sat=True):
    return SimpleNamespace(real=real, imag=imag, real_binary=binary(1),
                           imag_binary=binary(0), sat=sat, digits=30, precision_bits=100)

def forbidden(*args, **kwargs):
    pytest.fail("unexpected executable or fallback")

class FakeError(Exception):
    def __init__(self, kind):
        self.kind, self.reason = kind, "controlled"

def fake(monkeypatch, solve, version=sa.RAWMOCS_VERSION):
    monkeypatch.setitem(sys.modules, "rawmocs", SimpleNamespace(
        __version__=version, solve_file=solve, SolveError=FakeError))

def execute(tmp_path, **kwargs):
    p=tmp_path/"weighted.cnf"
    p.write_text(CNF)
    return sa.execute_solver(sa.get_solver_adapter("rawmocs"), p, kwargs.pop("timeout", 5),
        resource_resolver=forbidden, process_runner=forbidden, capture_decimal=True, **kwargs)

def test_python_api_dispatch(monkeypatch, tmp_path):
    calls=[]
    def solve(path, **kw):
        calls.append((Path(path).read_text(), kw))
        return result()
    fake(monkeypatch, solve)
    count=execute(tmp_path)
    assert count.solver_id=="rawmocs" and count.count.real==1 and count.count.imag==0
    assert calls[0][0]==CNF and calls[0][1]["digits"]==30 and calls[0][1]["mode"]=="auto"
    assert 0<calls[0][1]["timeout_ms"]<=5000 and len(calls)==1

@pytest.mark.parametrize("kind", ["TIMEOUT", "INVALID_INPUT", "CANCELLED"])
def test_failure_not_count(monkeypatch, tmp_path, kind):
    def solve(*a, **kw):
        raise FakeError(kind)
    fake(monkeypatch, solve)
    with pytest.raises(SolverTimeout if kind=="TIMEOUT" else sa.SolverExecutionError):
        execute(tmp_path)

def test_missing_or_wrong_version(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "rawmocs", None)
    with pytest.raises(sa.SolverExecutionError, match="unavailable"):
        execute(tmp_path)
    fake(monkeypatch, forbidden, "0.0.0")
    with pytest.raises(sa.SolverExecutionError, match="version mismatch"):
        execute(tmp_path)
    fake(monkeypatch, forbidden)
    with pytest.raises(SolverTimeout):
        execute(tmp_path, timeout=0)

@pytest.mark.parametrize("bad", ["unsat", "binary", "precision", "nan"])
def test_invalid_result(monkeypatch, tmp_path, bad):
    r=result()
    if bad=="unsat":r.sat=False
    elif bad=="binary":r.real_binary=binary(2)
    elif bad=="precision":r.precision_bits=53
    else:r.real="NaN"
    fake(monkeypatch, lambda *a, **kw:r)
    with pytest.raises(sa.SolverResultError):
        execute(tmp_path)

def test_tiny_component_lossless():
    # Exact stored binary value 2^-1000, decimal transport rounded to 30 digits.
    from decimal import Decimal, localcontext
    with localcontext() as ctx:
        ctx.prec=30
        token=str(Decimal(2)**-1000)
    r=result(imag=token)
    r.imag_binary=binary(1,-1000)
    count=rawmocs_count_from_result(r)
    assert count.imag!=0 and abs(count.imag-Fraction(1,2**1000))<=count.imag_print_half_unit

@pytest.mark.skipif(os.environ.get("QUPRS_RAWMOCS_ADMISSION") != "1",
                    reason="requires the admitted optional Python sdist and native-feature wheel")
def test_real_api_and_both_quprs_backends(tmp_path, monkeypatch):
    import rawmocs
    assert rawmocs.__version__==sa.RAWMOCS_VERSION
    p=tmp_path/"weighted.cnf"
    p.write_text(CNF)
    count=run_wmc(p, "rawmocs", timeout=5, preserve_count=True)
    assert count.real==1 and count.imag==0
    direct=rawmocs.solve(CNF)
    assert rawmocs_count_from_result(direct)==count
    original=rawmocs.solve_file
    calls=[]
    def observed(path, **kw):
        calls.append(kw)
        return original(path, **kw)
    monkeypatch.setattr(rawmocs,"solve_file",observed)
    for gates,want in [("t q[0];\n","not_equivalent"),("h q[0];\nh q[0];\n","equivalent")]:
        common=dict(tool_name="rawmocs",method="wmc_only",strategy="Difference",timeout=20)
        python=check_equivalence(QASM+gates,QASM,backend="python",**common)
        before=len(calls)
        rust=check_equivalence(QASM+gates,QASM,backend="rust",**common)
        assert len(calls)==before
        assert python.equivalent==rust.equivalent==want
        assert python.tool_name==rust.tool_name=="rawmocs"
        assert python.wmc_solver_invoked and rust.wmc_solver_invoked
    assert len(calls)==2
    before=len(calls)
    rr=check_equivalence(QASM,QASM,backend="python",tool_name="rawmocs",method="reduction_rules",timeout=10)
    assert rr.equivalent=="equivalent" and not rr.wmc_solver_invoked and len(calls)==before
