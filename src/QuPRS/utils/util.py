import platform
import resource
import uuid
from itertools import combinations, count

import numpy as np
import psutil
import symengine as se
import sympy as sp
from qiskit.circuit import Parameter, ParameterExpression
from qiskit.circuit.tools.pi_check import pi_check

from QuPRS.utils.verification_tolerances import (
    current_rr_tolerance, validate_rr_tolerance, record_rr_approximation,
)
from QuPRS.cache_manager.cache_decorator import tracked_lru_cache

_one_div_pi = 1 / se.pi


@tracked_lru_cache(maxsize=4096)
def logical_to_algebraic(expr, max_order=None):
    def calculate_expr(algebraic_exprs, max_order):
        n = len(algebraic_exprs)
        max_order = max_order if max_order else n
        expr = 0
        coefficients = [0] * (max_order + 1)
        coefficients[1] = 1
        for order in range(2, max_order + 1):
            coefficients[order] = -2 * coefficients[order - 1]

        # Generate all combinations up to max_order
        all_combinations = []
        for order in range(1, max_order + 1):
            if order > n:
                break
            all_combinations.extend(combinations(range(n), order))

        # Calculate the expression
        for comb in all_combinations:
            term = se.Rational(coefficients[len(comb)], 1)
            for idx in comb:
                term *= algebraic_exprs[idx]
            expr += term
        return expr

    if expr.is_Symbol:
        return expr
    if expr is sp.true or (expr is se.S.true):
        return se.S.One
    if expr is sp.false or (expr is se.S.false):
        return se.S.Zero

    if isinstance(expr, sp.Xor):
        algebraic_exprs = [logical_to_algebraic(arg, max_order) for arg in expr.args]
        return calculate_expr(algebraic_exprs, max_order)
    elif isinstance(expr, sp.And):
        return se.Mul(*[logical_to_algebraic(arg, max_order) for arg in expr.args])
    elif isinstance(expr, sp.Or):
        terms = [logical_to_algebraic(arg, max_order) for arg in expr.args]
        return se.S.One - se.Mul(*[1 - term for term in terms])
    elif isinstance(expr, sp.Not):
        return se.S.One - logical_to_algebraic(expr.args[0], max_order)

    return expr


@tracked_lru_cache(maxsize=2048)
def algebraic_to_logical(expr: sp.Expr | se.Expr) -> sp.Expr:
    # SymEngine's coefficient dictionaries may expose plain Python scalar
    # coefficients (e.g. 1 for a constant global phase). Preserve existing
    # symbolic expressions; normalize only scalars before inspecting flags.
    if isinstance(expr, (int, float)) and not isinstance(expr, bool):
        expr = se.sympify(expr)
    if expr.is_Add:
        factors = [algebraic_to_logical(arg) for arg in expr.args]
        expr = sp.Xor(*factors)
        return expr
    elif expr.is_Mul:
        factors = [algebraic_to_logical(arg) for arg in expr.args if not arg.is_Number]
        expr = sp.And(*factors)
        return expr
    else:
        return expr if not expr.is_Number else (expr > 0)


@tracked_lru_cache(maxsize=524288)
def _process_term_cached(term: se.Expr, mod_coeffs, linearize, drop_small, rr_tolerance, keep_phase):
    """Return (term, tolerance-discarded flag, deferred scalar flag).

    The flag is cached *with* the result: an LRU cache hit must not erase
    per-call approximation provenance. Exact modulo reductions do not count
    as numerical approximations.
    """
    # Cache scalar detection along with term normalization: repeated phase
    # monomials must not rebuild their free-symbol sets on every expression.
    if keep_phase and not term.free_symbols:
        return term, False, True
    tolerance = rr_tolerance if drop_small else 0

    if term.is_Mul:
        coeffs = []
        noncoeffs = []
        pi_flag = False

        for arg in term.args:
            if arg.is_Number:
                coeffs.append(arg)
            elif (
                linearize
                and arg.is_Pow
                and arg.args[1].is_positive
                and arg.args[1].is_integer
            ):
                noncoeffs.append(arg.args[0])
            elif arg == se.pi or arg == _one_div_pi:
                pi_flag = True
                coeffs.append(arg)
            else:
                noncoeffs.append(arg)
        coeff = se.Mul(*coeffs)
        if mod_coeffs and not pi_flag:
            coeff = coeff % mod_coeffs
            if coeff <= tolerance or coeff >= mod_coeffs - tolerance:
                return se.S.Zero, bool(drop_small and coeff != 0), False

        return se.Mul(coeff, *noncoeffs), False, False
    elif term.is_Number:
        term = term % mod_coeffs
        if term <= tolerance or term >= mod_coeffs - tolerance:
            return se.S.Zero, bool(drop_small and term != 0), False
        return term, False, False
    else:
        if mod_coeffs == 1:
            return se.S.Zero, False, False
        else:
            return term, False, False


def process_term(term: se.Expr, mod_coeffs=1, linearize=True, drop_small=True, *, rr_tolerance=None):
    """Normalize a term with explicit tolerance in the LRU cache key."""
    # Source construction (drop_small=False) is exact and independent of
    # the active per-call RR tolerance. Avoid a ContextVar read and keep one
    # shared cache identity for all such calls.
    if not drop_small:
        if rr_tolerance is not None:
            validate_rr_tolerance(rr_tolerance)
        tol = 0.0
    else:
        tol = current_rr_tolerance() if rr_tolerance is None else validate_rr_tolerance(rr_tolerance)
    value, dropped, _ = _process_term_cached(term, mod_coeffs, linearize, drop_small, tol, False)
    if dropped:
        record_rr_approximation()
    return value


@tracked_lru_cache(maxsize=65536)
def _reduce_expression_cached(
    expr: se.Expr, mod_coeffs, linearize, drop_small, rr_tolerance, preserve_scalar
):
    """Normalize once, caching the value together with approximation evidence."""
    expanded_expr = expr.expand()
    keep_phase = preserve_scalar and drop_small and mod_coeffs == 1
    if expanded_expr.is_Add:
        normalized = []
        scalar = se.S.Zero
        discarded = False
        for term in expanded_expr.args:
            value, dropped, is_scalar = _process_term_cached(
                term, mod_coeffs, linearize, drop_small, rr_tolerance, keep_phase
            )
            if is_scalar:
                scalar += term
                continue
            normalized.append(value)
            discarded |= dropped
        if scalar != se.S.Zero:
            # The scalar sum can itself remain an Add (e.g. a rational plus
            # a symbolic constant). Match the original drop_small=False
            # normalization instead of passing an Add to the term processor.
            scalar_terms = scalar.args if scalar.is_Add else (scalar,)
            for term in scalar_terms:
                value, _, _ = _process_term_cached(
                    term, mod_coeffs, linearize, False, rr_tolerance, False
                )
                normalized.append(value)
        result = se.Add(*normalized)
    else:
        is_scalar = keep_phase and not expanded_expr.free_symbols
        result, discarded, _ = _process_term_cached(
            expanded_expr, mod_coeffs, linearize,
            False if is_scalar else drop_small, rr_tolerance, False
        )
    return result, discarded


def reduce_expression(
    expr: se.Expr, mod_coeffs=1, linearize=True, drop_small=True, *,
    rr_tolerance=None, preserve_scalar=False,
):
    """Reduce with per-call tolerance; optionally preserve global source phase.

    Phase-polynomial callers pass preserve_scalar=True, while matcher coefficient
    checks use their unchanged tolerance-based zero classification.
    """
    # RR matching still uses its own per-call tolerance; exact
    # gate/source normalization does not. Canonicalize irrelevant cache
    # parameters without weakening explicit-argument validation.
    if not drop_small:
        if rr_tolerance is not None:
            validate_rr_tolerance(rr_tolerance)
        tol = 0.0
    else:
        tol = current_rr_tolerance() if rr_tolerance is None else validate_rr_tolerance(rr_tolerance)
    if not drop_small or mod_coeffs != 1:
        preserve_scalar = False
    value, discarded = _reduce_expression_cached(
        expr, mod_coeffs, linearize, drop_small, tol, preserve_scalar
    )
    if discarded:
        record_rr_approximation()
    return value


@tracked_lru_cache(maxsize=1024)
def div_pi(theta: se.Expr | sp.Expr | float | Parameter | ParameterExpression):
    if isinstance(theta, Parameter) or isinstance(theta, ParameterExpression):
        theta = se.sympify(
            pi_check(theta, output="qasm").replace("[", "_").replace("]", "")
        )
        theta = (theta / se.pi).expand()
    elif isinstance(theta, float):
        theta = se.sympify(sp.Rational(theta / np.pi)).expand()
    else:
        theta = theta / se.pi
    return theta


def fraction_to_nearest_binary(numerator, denominator, precision=10):
    # Get the integer part and fraction part
    integer_part = numerator // denominator
    fraction = numerator % denominator / denominator

    # Convert the integer part to binary
    binary_integer_part = bin(integer_part)[2:]  # Remove '0b'

    # Initialize the binary fraction string
    binary_fraction_part = "."

    # Calculate the binary representation of the fraction part
    for _ in range(precision):
        fraction *= 2
        bit = int(fraction)
        binary_fraction_part += str(bit)
        # Remove the integer part, keep the fraction part for the next calculation
        fraction -= bit

    # Rounding: check the next bit to decide whether to carry
    if fraction >= 0.5:
        # Carry from the last bit to the front
        binary_fraction_part = list(binary_fraction_part)
        for i in range(len(binary_fraction_part) - 1, 0, -1):
            if binary_fraction_part[i] == "1":
                binary_fraction_part[i] = "0"
            elif binary_fraction_part[i] == ".":
                continue
            else:
                binary_fraction_part[i] = "1"
                break
        else:
            # If all bits are carried to the front, add a '1' after the decimal point
            binary_fraction_part.insert(1, "1")

        binary_fraction_part = "".join(binary_fraction_part)

    # Final result
    return binary_integer_part + binary_fraction_part


def get_theta(imag, real):
    """Use np.arctan2 to directly calculate the θ value of e^(2πiθ) = z"""
    theta = np.arctan2(imag, real)
    theta = theta if theta >= 0 else theta + 2 * np.pi
    return theta


def find_new_variables(pathvar: set | frozenset, num_vars_needed=1) -> list[se.Symbol]:
    new_vars = []
    for i in count():
        if len(new_vars) >= num_vars_needed:
            break
        candidate_var = se.Symbol(f"y_{i}")
        if candidate_var not in pathvar:
            new_vars.append(candidate_var)
    return new_vars


def generate_unique_key():
    unique_key = str(uuid.uuid4())
    return unique_key


def set_safe_memory_limit():
    """
    Intelligently set a safe memory usage limit for the current process.

    This function attempts to set the process's address space (virtual memory) limit
    to 80% of the system's total physical memory, but ensures that the new limit does
    not exceed the current system hard limit. This helps prevent errors on strict
    environments such as macOS.

    If the system does not support this operation (e.g., Windows) or if any error occurs
    (e.g., insufficient permissions, missing modules), the function will silently do
    nothing.

    Notes:
        - On Unix-like systems, this uses the `resource` and `psutil` modules.
        - The soft limit is set to 70% of total memory or the new hard limit,
            whichever is lower.
        - On systems where the hard limit is unlimited, the desired value is used
            directly.
        - No action is taken on Windows or unsupported platforms.

    Exceptions:
        Any exceptions (ValueError, ImportError, AttributeError) are caught and ignored
        silently.
    """

    try:
        # Return immediately on unsupported systems (e.g., Windows)
        if platform.system() == "Windows":
            return

        # Get current limits and desired limit
        current_soft, current_hard = resource.getrlimit(resource.RLIMIT_AS)
        total_mem = psutil.virtual_memory().total
        desired_hard = int(total_mem * 0.8)

        # Compute the final hard limit: use the smaller of the desired value and current
        # system hard limit. If the current system hard limit is unlimited, use our
        # desired value directly
        new_hard = (
            min(desired_hard, current_hard)
            if current_hard != resource.RLIM_INFINITY
            else desired_hard
        )

        # The soft limit cannot exceed the hard limit
        new_soft = min(int(total_mem * 0.7), new_hard)

        # Apply the new limits
        resource.setrlimit(resource.RLIMIT_AS, (new_soft, new_hard))

    except (ValueError, ImportError, AttributeError):
        # Catch all possible errors (insufficient permissions, missing modules, etc.)
        # and silently ignore
        pass
