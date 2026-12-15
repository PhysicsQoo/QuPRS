"""Solver-inclusive Simulation identity and post-measurement receipts."""
import os
from benchmarks.codspeed.outcome import classify
LEGACY_SUITE_ID="quprs-solver-inclusive-simulation-44-v1"
PREVIOUS_SUITE_ID="quprs-solver-inclusive-simulation-44-v2"
NEGATIVE_SUITE_ID="quprs-solver-inclusive-simulation-44-v3"
MIXED_SUITE_ID="quprs-solver-inclusive-simulation-44-v4"
PRIMARY_MIXED_SUITE_ID="quprs-solver-inclusive-simulation-48-v5"
PRIMARY_EQ_SUITE_ID="quprs-solver-inclusive-simulation-48-v6"
SUITE_ID="quprs-solver-inclusive-simulation-48-v7"
# Per-case measurement scope is unchanged; preserve the URI of retained cases.
SUFFIX="_solver_inclusive_v1"
def enabled():
    return os.getenv("QUPRS_SOLVER_INCLUSIVE_SIMULATION")=="1"
def canonical_uri(uri):
    head, sep, tail=uri.partition("[")
    if not head.endswith(SUFFIX):
        raise ValueError(f"Missing solver-inclusive benchmark identity: {uri}")
    return head[:-len(SUFFIX)]+sep+tail
def record_verification(record_property,result,solver=None):
    verdict = str(result.equivalent)
    classification = classify(verdict) if enabled() else None
    invoked = result.wmc_solver_invoked
    # Preserve the historical decisive receipt convention; for incomplete
    # attempts do not turn absent invocation evidence into an asserted False.
    if classification in (None, "DECISIVE"):
        invoked = bool(invoked)
    record_property("quprs_solver_invoked",invoked)
    record_property("quprs_requested_solver",solver or "none")
    record_property("quprs_verdict",verdict)
    if enabled():
        record_property("quprs_completion",classification)
        record_property("quprs_completed_verification_sample",classification == "DECISIVE")
