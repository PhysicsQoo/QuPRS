"""Check native CodSpeed fixture behavior when ordinary pytest is not timing."""
import pytest

def test_codspeed_fixture_executes_ordinary_correctness_once(codspeed_benchmark, request):
    if request.config.getoption("--codspeed", default=False):
        pytest.skip("ordinary correctness contract")
    import os
    if "CODSPEED_ENV" in os.environ:
        pytest.skip("ordinary correctness contract")
    calls = []
    def verify():
        calls.append(True)
        return "equivalent"
    assert codspeed_benchmark(verify) == "equivalent"
    assert calls == [True]
