"""R4: public default changes only backend, never solver or tolerance."""
import inspect
import os
import pytest
from qiskit import QuantumCircuit
from QuPRS import check_equivalence

QASM='OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\n'

def test_public_default_signature():
    p=inspect.signature(check_equivalence).parameters
    assert p["backend"].default=="rust"
    assert p["tool_name"].default=="gpmc"
    assert p["method"].default=="hybrid"
    assert p["gpmc_precision_digits"].default==30
    assert p["approximate_distance_tolerance"].default==1e-8

@pytest.mark.parametrize("backend", ["invalid", "", None])
def test_invalid_backend_fails_closed(backend):
    with pytest.raises(ValueError, match="backend must be"):
        check_equivalence("invalid input","invalid input",backend=backend)

@pytest.mark.skipif(os.environ.get("QUPRS_RAWMOCS_ADMISSION")!="1",
                    reason="requires exact installed admission wheel and pinned GPMC")
@pytest.mark.parametrize("source_kind", ["qasm","qiskit"])
@pytest.mark.parametrize("solver", ["gpmc","rawmocs"])
def test_omitted_backend_matches_explicit_rust(source_kind,solver):
    if source_kind=="qasm":
        a,b=QASM+"t q[0];\n",QASM
    else:
        a,b=QuantumCircuit(1),QuantumCircuit(1)
        a.t(0)
    common=dict(method="wmc_only",timeout=30)
    if solver=="rawmocs":
        common["tool_name"]=solver
    implicit=check_equivalence(a,b,**common)
    explicit=check_equivalence(a,b,backend="rust",**common)
    legacy=check_equivalence(a,b,backend="python",**common)
    for result in (implicit,explicit,legacy):
        assert result.equivalent=="not_equivalent"
        assert result.tool_name==solver
        assert result.wmc_solver_invoked
    assert implicit.wmc_numerical_verdict==explicit.wmc_numerical_verdict
    assert implicit.wmc_printed_verdict==explicit.wmc_printed_verdict
    assert implicit.Statistics==explicit.Statistics
    assert implicit.final_pathsum==explicit.final_pathsum

@pytest.mark.skipif(os.environ.get("QUPRS_RAWMOCS_ADMISSION")!="1",
                    reason="requires exact installed admission wheel and pinned GPMC")
def test_default_rust_isolated_and_no_python_solver_import(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules,"rawmocs",None)
    for tool in ("gpmc","rawmocs"):
        opts=dict(tool_name=tool,method="wmc_only",timeout=30,safe_mode=True)
        a=check_equivalence(QASM+"t q[0];\n",QASM,**opts)
        b=check_equivalence(QASM+"t q[0];\n",QASM,backend="rust",**opts)
        assert a.equivalent==b.equivalent=="not_equivalent"
        assert a.tool_name==b.tool_name==tool
        assert a.wmc_solver_invoked and b.wmc_solver_invoked
    rr=check_equivalence(QASM,QASM,method="reduction_rules",tool_name="rawmocs",timeout=10)
    assert rr.equivalent=="equivalent" and not rr.wmc_solver_invoked
