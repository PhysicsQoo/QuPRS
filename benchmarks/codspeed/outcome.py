"""Separate a returned verification outcome from measurement execution.

Only explicit public verifier statuses are accepted. Exceptions, process
failures, unsupported statuses and wrong decisive verdicts remain errors.
A resource-limited measurement is a scheduling observation, not a completed
verification performance sample. This policy does not waive correctness gates.
"""
DECISIVE = frozenset({"equivalent", "equivalent*", "not_equivalent"})
RESOURCE_LIMITS = frozenset({"Timeout", "MemoryOut"})
INCONCLUSIVE = frozenset({"unknown", "Unknown"})


def classify(verdict):
    if verdict in DECISIVE:
        return "DECISIVE"
    if verdict in RESOURCE_LIMITS:
        return "RESOURCE_LIMITED"
    if verdict in INCONCLUSIVE:
        return "INCONCLUSIVE"
    raise ValueError(f"Unrecognized verification outcome: {verdict!r}")


def expected_outcome(verdict, expected, invoked, *, require_solver=False):
    classification = classify(verdict)
    if invoked is not None and type(invoked) is not bool:
        raise ValueError("Invalid solver invocation evidence")
    if classification == "DECISIVE":
        wanted = {"equivalent", "equivalent*"} if expected == "positive" else {expected}
        if verdict not in wanted:
            raise ValueError(f"Incorrect verdict {verdict!r}; expected {expected!r}")
        if require_solver and invoked is not True:
            raise ValueError("Decisive solver benchmark did not invoke the requested solver")
        return "EXPECTED_VERDICT"
    return classification
