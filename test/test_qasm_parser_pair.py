"""Research-only: original Feynman benchmark with separate ABA measurement identities."""
import os

import pytest
from _benchmark_cases import FEYNMAN_CASES
from test_Feynman import generate_test
from benchmarks.codspeed.solver_inclusive_scope import record_verification


@pytest.mark.parametrize("position", [pytest.param(x, id=f"position_{x}") for x in ("A1", "B", "A2")])
@pytest.mark.parametrize("file_name,strategy,switch", FEYNMAN_CASES)
def test_parser_paired_simulation(codspeed_benchmark, position, file_name, strategy, switch,
                                  record_property):
    assert position == os.environ["QUPRS_PARSER_POSITION"]
    result = codspeed_benchmark(generate_test, file_name, strategy=strategy,
                                switch=switch, backend="rust")
    record_verification(record_property, result)
    assert str(result.equivalent) in {"equivalent", "equivalent*"}
    assert not bool(result.wmc_solver_invoked)
