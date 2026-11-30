"""Pure offline regression of print resolution (no solver invocation)."""
from fractions import Fraction
import pytest
from benchmarks.codspeed.printed_count_contract import compare_print_intervals


def observation(real, imag, re_width, im_width):
    return {"values":[real, imag], "half_units":[re_width, im_width]}


def test_observed_vqe4_rounding_scale():
    # Centers from failed CI 46266696693. Synthetic half-unit widths model
    # the displayed decimal precision; actual widths are parsed from raw
    # stdout in the native gate, never inferred from these rational centers.
    g = observation("-92298090645657019191765647241/500000000000000000000000000000000000000",
                    "148291040037893051389227955567/100000000000000000000000",
                    "1e-40", "1e-23")
    a = observation("-184596181/1000000000000000000", "7414552/5",
                    "5e-19", "0.05")
    receipt = compare_print_intervals(g,a)
    assert receipt["status"] == "PRINT_INTERVAL_OVERLAP"
    assert Fraction(receipt["max_relative_or_absolute_gap"]) > Fraction("1e-12")
    assert receipt["arithmetic_certified"] is False
    assert receipt["matched_working_precision"] is False


def test_disjoint_one_component_fails_even_if_scale_large():
    with pytest.raises(AssertionError, match="PRINT_INTERVAL_DISJOINT"):
        compare_print_intervals(observation("0","1e9","0","0"),
                                observation("0.01","1e9","0.001","0.5"))


def test_boundary_touching_is_overlap():
    receipt = compare_print_intervals(observation("0","-2","0.1","0.1"),
                                      observation("0.2","-2.2","0.1","0.1"))
    assert receipt["component_overlap"] == [True, True]


def test_invalid_negative_half_unit_fails():
    with pytest.raises(AssertionError):
        compare_print_intervals(observation("0","0","-0.1","0"),
                                observation("0","0","0","0"))
