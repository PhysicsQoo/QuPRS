"""Solver-inclusive Simulation identity and post-measurement receipts."""
import os
SUITE_ID="quprs-solver-inclusive-simulation-44-v1"
SUFFIX="_solver_inclusive_v1"
def enabled():
    return os.getenv("QUPRS_SOLVER_INCLUSIVE_SIMULATION")=="1"
def canonical_uri(uri):
    head, sep, tail=uri.partition("[")
    if not head.endswith(SUFFIX):
        raise ValueError(f"Missing solver-inclusive benchmark identity: {uri}")
    return head[:-len(SUFFIX)]+sep+tail
def record_verification(record_property,result,solver=None):
    record_property("quprs_solver_invoked",bool(result.wmc_solver_invoked))
    record_property("quprs_requested_solver",solver or "none")
    record_property("quprs_verdict",str(result.equivalent))
