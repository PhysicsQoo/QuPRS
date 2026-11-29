import math
import signal
import threading
import time
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
from qiskit import QuantumCircuit, qasm2, qasm3

from QuPRS import config
from QuPRS.utils.verification_tolerances import (
    DEFAULT_RR_TOLERANCE, validate_rr_tolerance, scoped_rr_tolerance,
    begin_rr_approximation_tracking, finish_rr_approximation_tracking,
    rr_approximation_used, record_rr_approximation,
)
from QuPRS.interface.gate_library import gate_map, support_gate_set
from QuPRS.pathsum import PathSum, Register
from QuPRS.pathsum.statistics import StatisticsManager
from QuPRS.utils.verification_timeout import VerificationTimeout
from QuPRS.utils.solver_process import SolverTimeout
from QuPRS.utils.util import set_safe_memory_limit



def _warn_ganak_print_resolution(
    solver: str, observed_resolution: float | None, requested: float,
) -> None:
    """Report observed *output* granularity, without changing the verdict."""
    if solver != "ganak" or observed_resolution is None:
        return
    import warnings
    warnings.warn(
        "Ganak printed-count rounding resolution at this normalized count "
        f"(estimated projective-distance scale {observed_resolution:.6g}) "
        f"is coarser than requested approximate_distance_tolerance={requested:.6g}. "
        "The WMC verdict is a solver-dependent numerical observation, "
        "not a guaranteed decision at the requested resolution.",
        RuntimeWarning,
        stacklevel=3,
    )


def _warn_hybrid_approximate_rr_wmc(method, wmc_entered, approximated):
    """Warn without changing the one-distance numerical verdict.

    RR may legitimately discard a tiny non-global source phase. The WMC
    result then classifies that reduced residual, rather than certifying
    the original source's exact projective-distance threshold.
    """
    if method != "hybrid" or not wmc_entered or not approximated:
        return
    import warnings
    warnings.warn(
        "Hybrid WMC received an RR-approximated residual PathSum; "
        "its projective-distance verdict can differ from the original "
        "source circuit near approximate_distance_tolerance. "
        "Use rr_tolerance=0 or method='wmc_only' for a source-distance "
        "check. The WMC distance verdict is unchanged.",
        RuntimeWarning,
        stacklevel=3,
    )


def _rr_rational_diagonal_phase(phase, bits, tolerance):
    """Return scalar cycles only for a certified small non-global residual.

    Callers must establish no bound variables and exact Boolean identity.
    Python phase coefficients in this path are rational cycles. Reject
    non-rational coefficients, non-input symbols and non-squarefree terms;
    never round or rewrite the residual. Match native RR's strict aggregate
    bound, independent of the WMC projective distance threshold.
    """
    if tolerance <= 0:
        return None
    import sympy as sp

    variables = tuple(sp.Symbol(str(bit)) for bit in bits)
    if not variables:
        return None
    expr = sp.sympify(phase)
    if expr.atoms(sp.Float) or not expr.free_symbols.issubset(set(variables)):
        return None
    try:
        poly = sp.Poly(expr, *variables, domain=sp.QQ)
    except (sp.PolynomialError, sp.CoercionFailed):
        return None
    upper = sp.S.Zero
    scalar = sp.S.Zero
    cap = sp.Rational(float(tolerance))
    for powers, coeff in poly.terms():
        if any(power > 1 for power in powers):
            return None
        if not any(powers):
            scalar = coeff
            continue
        wrapped = coeff % 1
        upper += min(wrapped, 1 - wrapped)
        if upper >= cap:
            return None
    return scalar if 0 < upper < cap else None


def timeout_handler(signum, frame):
    raise VerificationTimeout("Operation timed out")



def _qiskit_global_phase_cycles(circuit: QuantumCircuit):
    """Qiskit numeric global phase in PathSum's 2*pi-cycle convention.

    Qiskit may already have converted source QASM3 expressions into a float.
    This preserves the numeric scalar that Qiskit represents; it is not a
    certificate of source-literal exact angle fidelity. An unbound or
    non-finite global phase must fail closed rather than disappear.
    """
    import symengine as se
    import sympy as sp

    try:
        phase = float(circuit.global_phase)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "Python backend requires a bound numeric QuantumCircuit.global_phase"
        ) from exc
    if not math.isfinite(phase):
        raise ValueError("Python backend requires a finite QuantumCircuit.global_phase")
    if phase == 0.0:
        return se.S.Zero
    # Rationalize the *already represented* binary64 value, without another
    # fixed decimal truncation or using the RR tolerance as a parser policy.
    return se.sympify(sp.Rational(phase / math.tau))


def _add_global_phase_cycles(pathsum_circuit: PathSum, cycles):
    """Attach scalar phase without modifying gates, RR, or solver policy."""
    if cycles == 0:
        return pathsum_circuit
    from QuPRS.utils.util import reduce_expression
    new_phase = reduce_expression(pathsum_circuit.P + cycles, drop_small=False)
    return PathSum(
        new_phase, pathsum_circuit.f, pathsum_circuit.pathvar,
        pathsum_circuit._stats,
    )


def build_circuit(
    circuit: QuantumCircuit, initial_state: Optional[Sequence[object]] = None
) -> PathSum:
    pathsum_circuit = initialize(circuit, initial_state)
    gate_list = get_gates(circuit)
    for gate in gate_list:
        assert gate[0] in support_gate_set, "Not support %s gate yet." % gate[0]
        # print(pathsum_circuit, gate)
        pathsum_circuit = gate_map(
            pathsum_circuit,
            gate[0],
            gate[1],
            gate[2],
        )

    return _add_global_phase_cycles(
        pathsum_circuit, _qiskit_global_phase_cycles(circuit)
    )


def initialize(
    circuit: QuantumCircuit, initial_state: Optional[Sequence[object]] = None
) -> PathSum:
    """
    Construct initial PathSum and the name mapping.
    """
    qiskit_regs = circuit.qregs
    if not qiskit_regs:
        return PathSum.QuantumCircuit(
            Register(circuit.num_qubits, "q"), initial_state=initial_state
        )
    regs = [Register(reg.size, reg.name) for reg in qiskit_regs]
    return PathSum.QuantumCircuit(*regs, initial_state=initial_state)


def get_gate(circuit: QuantumCircuit, gate):
    """Get a gate properties."""
    gate_name = gate.operation.name
    gate_params = gate.operation.params
    qubits_old = gate.qubits
    qubits = []
    for qubit in qubits_old:
        qubits.append(circuit.find_bit(qubit).index)
    return gate_name, tuple(qubits), tuple(gate_params)


def get_gates(circuit: QuantumCircuit):
    gates = []
    for gate in circuit.data:
        # The public API proves unitary circuit equivalence, not instrument
        # or classical-outcome equivalence. Measurement/reset cannot be
        # interpreted as a unitary identity, even if the QASM importer
        # successfully parses them.
        if gate.operation.name in ("measure", "reset"):
            raise ValueError(
                "Non-unitary Qiskit instruction "
                f"'{gate.operation.name}' is unsupported for equivalence"
            )
        gates.append(get_gate(circuit, gate))
    return gates


def add_gate(
    pathsum_circuit: PathSum, gate, is_bra=False, count=0, debug=False
) -> tuple[PathSum, int]:
    assert gate[0] in support_gate_set, "Not support %s gate yet." % gate[0]
    if debug:
        print(f"gate:{gate}, is_bra: {is_bra}")
    pathsum_circuit = gate_map(
        pathsum_circuit,
        gate[0],
        gate[1],
        gate[2],
        is_bra,
    )

    count += 1
    if debug:
        print(count, pathsum_circuit)
    return pathsum_circuit, count


def load_circuit(circuit: str) -> QuantumCircuit:
    """
    Load a Qiskit circuit from a file or qasm string.

    Args:
        circuit (str): The path to the QASM file or a QASM string.

    Returns:
        QuantumCircuit: The loaded Qiskit circuit.
    """
    if isinstance(circuit, str):
        if circuit.endswith(".qasm"):
            f = open(circuit, "r")
            data = f.read()
            if "OPENQASM 3.0" in data:
                return qasm3.load(circuit)
            else:
                return qasm2.load(circuit)
        elif "OPENQASM" in circuit:
            if "OPENQASM 3.0" in circuit:
                return qasm3.loads(circuit)
            else:
                return qasm2.loads(circuit)
        else:
            raise ValueError("Invalid circuit format")
    elif isinstance(circuit, QuantumCircuit):
        return circuit


def _rust_qiskit_scalar_options(circuit1, circuit2):
    """Transport finite numeric Qiskit scalars separately from QASM."""
    def phase_of(circuit):
        if not isinstance(circuit, QuantumCircuit):
            return 0.0
        try:
            phase = float(circuit.global_phase)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Rust backend requires a bound numeric QuantumCircuit.global_phase") from exc
        if not math.isfinite(phase):
            raise ValueError("Rust backend requires a finite QuantumCircuit.global_phase")
        return phase
    first, second = phase_of(circuit1), phase_of(circuit2)
    if first == second:
        return {}
    def encoded(value):
        n, d = value.as_integer_ratio()
        return f"{n}/{d}"
    return {key: encoded(value) for key, value in
            (("scalar1_radians", first), ("scalar2_radians", second)) if value != 0.0}


# =============================================================================
# check_equivalence: Unified Quantum Circuit Equivalence Checking Interface
# =============================================================================
# This function provides a unified interface for verifying the equivalence of two
# quantum circuits using various verification methods, including reduction rules,
# weighted model counting (WMC), or a hybrid approach. It is designed to be
# extensible and follows the documentation and code style conventions of this
# project. All lines are wrapped to comply with E501, and spacing follows E226.
# =============================================================================


def check_equivalence(
    circuit1: str | QuantumCircuit,
    circuit2: str | QuantumCircuit,
    method: str = "hybrid",
    strategy: str = "Difference",
    tool_name: str = "gpmc",
    timeout: int = 600,
    safe_mode: bool = False,
    backend: str = "rust",
    wmc_phase_tolerance: float | None = None,
    approximate_distance_tolerance: float | None = 1e-8,
    rr_tolerance: float | None = None,
    phase_tolerance: float | None = None,
    gpmc_precision_digits: int = 30,
) -> "EquivalenceCheckResult":
    """
    Check whether two quantum circuits are equivalent using different verification
    methods.

    Args:
        circuit1 (str | QuantumCircuit): The first quantum circuit to compare. It can
            be a file path or a Qiskit circuit object.
        circuit2 (str | QuantumCircuit): The second quantum circuit to compare. It can
            be a file path or a Qiskit circuit object.
        method (str, optional): Verification method. Default is "hybrid".
            - 'hybrid': Uses both Reduction Rules (RR) and Weighted Model Counting
              (WMC). This is the recommended mode.
            - 'reduction_rules': Uses only Reduction Rules. If reduction is
              incomplete, returns 'unknown'.
            - 'wmc_only': Uses Weighted Model Counting (WMC), without
              reduction-rule matching. Python still normalizes phase
              coefficients while building the PathSum, but preserves
              small nonzero input phases rather than removing them
              using the local reduction tolerance.
        strategy (str, optional): Internal strategy for handling quantum gates.
            Default is "Difference".
            - 'Difference': Uses a difference-based strategy.
            - 'Proportional': Uses a proportional strategy.
            - 'Naive': Uses a naive strategy.
            - 'Straightforward': Uses a straightforward strategy.
        tool_name (str, optional): External WMC solver selection: "gpmc"
            (default), "ganak", or "rawmocs". RaWMoCS uses its optional
            Python API for backend="python" and the rawmocs-native Cargo
            feature for backend="rust".
            This applies when a weighted count is
            required, including Hybrid fallback and WMC-only runs. QuPRS
            does not silently switch to another solver on failure.
        backend (str, optional): "rust" (default) invokes the native engine
            through the PyO3 extension; "python" explicitly selects the
            original Python symbolic implementation. With safe_mode=True, the Rust
            backend is supervised in an isolated worker, not via the
            standalone Rust CLI.
        timeout (int, optional): Requested deadline in seconds (default 600).
            The external WMC subprocess consumes only the remaining monotonic
            budget. In-process Rust and Python symbolic work on a non-main
            thread are NOT subject to a strict end-to-end hard timeout.
            Rust safe_mode=True supervises a separate worker with a monotonic
            deadline; parent-side Qiskit serialization remains non-preemptible.
            Solver/process/parse failures do not imply circuit inequivalence.
        safe_mode (bool, optional): For the Python backend, use the existing
            strategy isolation; for the Rust backend, invoke PyO3 inside an
            isolated child worker with bounded IPC and a supervised deadline.
            Worker isolation alone does not guarantee a physical-memory cap
            or cleanup of solver processes that detach from its process group.
            Default is False.
        rr_tolerance (float | None): Per-call RR numerical coefficient matching.
            Defaults to 1e-10. Preserves small source phase terms.
        phase_tolerance (float | None): Phase zero classification in radians
            for RR and WMC; conflicts with a different wmc_phase_tolerance.
        wmc_phase_tolerance (float | None): WMC phase threshold separating
            "equivalent" and "equivalent*" for near-unit magnitudes.
            None uses config.WMC_PHASE_TOLERANCE.
        approximate_distance_tolerance (float | None): Projective Hilbert-Schmidt
            distance threshold in (0, 1), default 1e-8. None means the
            same default, not the removed magnitude classifier. Finite
            counts use one central printed-count distance verdict;
            raw printed uncertainty remains separately diagnostic.
        gpmc_precision_digits (int): GPMC complex MPFR output/working digits:
            30 by default or explicitly 90. Independent from distance tolerance.

    Returns:
        EquivalenceCheckResult: A dataclass containing the verdict string
            in the equivalent field, timing/solver diagnostics, and the
            final symbolic PathSum. This is not a result dictionary.
    """
    if backend not in ("rust", "python"):
        raise ValueError("backend must be \"rust\" or \"python\"")
    rr_tolerance = validate_rr_tolerance(
        DEFAULT_RR_TOLERANCE if rr_tolerance is None else rr_tolerance
    )
    if phase_tolerance is not None:
        if wmc_phase_tolerance is not None and wmc_phase_tolerance != phase_tolerance:
            raise ValueError("phase_tolerance conflicts with wmc_phase_tolerance")
        wmc_phase_tolerance = phase_tolerance
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("timeout must be a positive integer number of seconds")
    # One public WMC metric: projective distance, default 1e-8.
    if approximate_distance_tolerance is None:
        approximate_distance_tolerance = 1e-8
    eps = approximate_distance_tolerance
    if (isinstance(eps, bool) or not isinstance(eps, (int, float))
        or not math.isfinite(eps) or not 0 < eps < 1):
        raise ValueError("approximate_distance_tolerance must be finite and in (0, 1)")
    if wmc_phase_tolerance is None:
        wmc_phase_tolerance = config.WMC_PHASE_TOLERANCE
    if (isinstance(wmc_phase_tolerance, bool)
        or not isinstance(wmc_phase_tolerance, (int, float))
        or not math.isfinite(wmc_phase_tolerance)
        or not 0 < wmc_phase_tolerance < 1):
        raise ValueError("wmc_phase_tolerance must be finite and in (0, 1)")
    if type(gpmc_precision_digits) is not int or gpmc_precision_digits not in (30, 90):
        raise ValueError("gpmc_precision_digits must be 30 or 90")
    if tool_name != "gpmc" and gpmc_precision_digits != 30:
        raise ValueError("gpmc_precision_digits=90 only applies to GPMC")
    # Validate method argument
    if method not in ["hybrid", "reduction_rules", "wmc_only"]:
        raise ValueError(
            "Invalid method parameter. Choose from 'hybrid', "
            "'reduction_rules', or 'wmc_only'."
        )

    if backend == "rust":
        scalar_options = _rust_qiskit_scalar_options(circuit1, circuit2)
        request_started = time.monotonic()
        request_deadline = request_started + timeout
        from QuPRS import _pathsum_rust
        
        # Load circuits as QASM strings to pass to Rust if they are QuantumCircuits
        if isinstance(circuit1, QuantumCircuit):
            transport1 = circuit1.copy() if circuit1.global_phase != 0 else circuit1
            if transport1 is not circuit1:
                transport1.global_phase = 0
            c1_input = qasm3.dumps(transport1) if "OPENQASM 3.0" in getattr(circuit1, 'qasm', lambda: '')() else qasm2.dumps(transport1)
        else:
            c1_input = circuit1
            
        if isinstance(circuit2, QuantumCircuit):
            transport2 = circuit2.copy() if circuit2.global_phase != 0 else circuit2
            if transport2 is not circuit2:
                transport2.global_phase = 0
            c2_input = qasm3.dumps(transport2) if "OPENQASM 3.0" in getattr(circuit2, 'qasm', lambda: '')() else qasm2.dumps(transport2)
        else:
            c2_input = circuit2

        if safe_mode:
            from QuPRS.interface.rust_isolation import run_isolated
            remaining = int(request_deadline - time.monotonic())
            if remaining < 1:
                rust_res = {
                    "status": "Timeout",
                    "verification_time_sec": time.monotonic() - request_started,
                }
            else:
                rust_res = run_isolated(
                    c1_input, c2_input,
                    options={
                        "method": method,
                        "strategy": strategy,
                        "tool_name": tool_name,
                        "wmc_phase_tolerance": wmc_phase_tolerance,
                        "approximate_distance_tolerance": approximate_distance_tolerance,
                        "rr_tolerance": rr_tolerance,
                        "gpmc_precision_digits": gpmc_precision_digits,
                        "phase_tolerance": wmc_phase_tolerance,
                        "timeout": remaining,
                        **scalar_options,
                    },
                    request_started=request_started,
                    request_deadline=request_deadline,
                )
        elif tool_name == "rawmocs":
            # This optional native library never resolves a solver executable.
            remaining = int(request_deadline - time.monotonic())
            if remaining < 1:
                rust_res = {"status": "Timeout", "verification_time_sec": time.monotonic() - request_started}
            else:
                rust_res = _pathsum_rust.check_equivalence(
                    c1_input, c2_input, method=method, strategy=strategy,
                    tool_name=tool_name, timeout=remaining, safe_mode=False,
                    wmc_phase_tolerance=wmc_phase_tolerance,
                    approximate_distance_tolerance=approximate_distance_tolerance,
                    rr_tolerance=rr_tolerance, phase_tolerance=wmc_phase_tolerance,
                    gpmc_precision_digits=gpmc_precision_digits,
                    **scalar_options,
                )
        else:
            import os
            from QuPRS.utils import WMC, get_ganak_path
            from QuPRS.utils.solver_process import SOLVER_ENV_LOCK
            environment_key = f"QUPRS_{tool_name.upper()}_PATH"
            # Account for time spent serializing QASM AND waiting on the global
            # executable-override lock. A queued request must never get a fresh
            # full timeout budget after another verification finishes.
            acquired = SOLVER_ENV_LOCK.acquire(
                timeout=max(0.0, request_deadline - time.monotonic())
            )
            if not acquired:
                rust_res = {
                    "status": "Timeout",
                    "verification_time_sec": time.monotonic() - request_started,
                }
            else:
                try:
                    # Rust core accepts whole seconds. Floor rather than round up
                    # so that acquiring the lock does not extend the deadline.
                    remaining = int(request_deadline - time.monotonic())
                    if remaining < 1:
                        rust_res = {
                            "status": "Timeout",
                            "verification_time_sec": time.monotonic() - request_started,
                        }
                    else:
                        previous_path = os.environ.get(environment_key)
                        # Keep resource extraction alive and never leak a temporary
                        # executable path into a later independent verification.
                        resource = get_ganak_path(verify=False) if tool_name == "ganak" else WMC(tool_name)
                        with resource as exe_path:
                            os.environ[environment_key] = str(exe_path)
                            try:
                                remaining = int(request_deadline - time.monotonic())
                                if remaining < 1:
                                    rust_res = {
                                        "status": "Timeout",
                                        "verification_time_sec": time.monotonic() - request_started,
                                    }
                                else:
                                    rust_res = _pathsum_rust.check_equivalence(
                                        c1_input,
                                        c2_input,
                                        method=method,
                                        strategy=strategy,
                                        tool_name=tool_name,
                                        timeout=remaining,
                                        safe_mode=safe_mode,
                                        wmc_phase_tolerance=wmc_phase_tolerance,
                                        approximate_distance_tolerance=approximate_distance_tolerance,
                                        rr_tolerance=rr_tolerance,
                                        phase_tolerance=wmc_phase_tolerance,
                                        gpmc_precision_digits=gpmc_precision_digits,
                                        **scalar_options,
                                    )
                            finally:
                                if previous_path is None:
                                    os.environ.pop(environment_key, None)
                                else:
                                    os.environ[environment_key] = previous_path
                finally:
                    SOLVER_ENV_LOCK.release()
        # Parse rust result dict into EquivalenceCheckResult
        # Handle string mappings
        equiv_map = {
            "Equivalent": "equivalent",
            "Equivalent (Up to Global Phase)": "equivalent*",
            "Not Equivalent": "not_equivalent",
            "Timeout": "Timeout",
            "MemoryOut": "MemoryOut",
        }
        mapped_equiv = equiv_map.get(rust_res.get("status"), "unknown")
        if rust_res.get("status") == "Unknown" and method == "reduction_rules":
            mapped_equiv = "unknown"
        elif rust_res.get("status") == "Unknown":
            mapped_equiv = "unknown"
            
        # WMC classification is numerical evidence, not an exact proof.
        rust_wmc_numerical_verdict = (
            rust_res.get("wmc_numerical_verdict")
            if rust_res.get("wmc_solver_time_sec") is not None
            and mapped_equiv in ("equivalent", "equivalent*", "not_equivalent", "unknown")
            else None
        )

        _warn_hybrid_approximate_rr_wmc(
            method,
            rust_res.get("wmc_time_sec") is not None,
            bool(rust_res.get("rr_residual_approximate", False)),
        )
        _warn_ganak_print_resolution(
            tool_name, rust_res.get("wmc_print_resolution_distance"),
            approximate_distance_tolerance,
        )
        return EquivalenceCheckResult(
            qubit_num=rust_res.get("qubits", 0),
            gate_num=rust_res.get("gates1", 0),
            gate_num2=rust_res.get("gates2", 0),
            method=method,
            strategy=strategy,
            equivalent=mapped_equiv,
            verification_time=rust_res.get("verification_time_sec", 0.0),
            pathsum_time=rust_res.get("pathsum_time_sec", 0.0),
            final_pathsum=rust_res.get("final_ps", "N/A"),
            progress="N/A",  # Not tracked same way in rust
            Statistics=rust_res.get("stats", {}), # In python it's a StatisticsManager, but keeping dict for print compatibility
            to_DIMACS_time=rust_res.get("wmc_dimacs_time_sec"),
            tool_name=tool_name,
            tool_time=rust_res.get("wmc_solver_time_sec"),
            wmc_time=rust_res.get("wmc_time_sec"),
            CNF=None,
            expect=None,
            log_wmc=None,
            wmc_numerical_verdict=rust_wmc_numerical_verdict,
            wmc_phase_tolerance=wmc_phase_tolerance,
            approximate_distance_tolerance=approximate_distance_tolerance,
            wmc_printed_verdict=rust_res.get("wmc_printed_verdict"),
            wmc_precision_reason=rust_res.get("wmc_precision_reason"),
            wmc_print_resolution_distance=rust_res.get("wmc_print_resolution_distance"),
            wmc_solver_invoked=rust_res.get("wmc_solver_invoked"),
            rr_approximate=rust_res.get("rr_approximate", False),
        )
    try:
        from QuPRS.utils.strategy import Strategy

        strategy_obj = Strategy.get(strategy)
    except ValueError as e:
        raise e


    start_time = time.time()
    deadline = time.monotonic() + timeout

    # Load circuits from file, QASM string, or QuantumCircuit
    qiskit_circuit1 = load_circuit(circuit1)
    qiskit_circuit2 = load_circuit(circuit2)

    if qiskit_circuit1.num_qubits != qiskit_circuit2.num_qubits:
        return EquivalenceCheckResult(
            qubit_num=max(qiskit_circuit1.num_qubits, qiskit_circuit2.num_qubits),
            gate_num=len(qiskit_circuit1.data),
            gate_num2=len(qiskit_circuit2.data),
            method=method,
            strategy=strategy,
            equivalent="not_equivalent",
            wmc_phase_tolerance=wmc_phase_tolerance,
            approximate_distance_tolerance=approximate_distance_tolerance,
            wmc_solver_invoked=False,
            verification_time=0.0,
            pathsum_time=0.0,
            final_pathsum="N/A",
            progress="0/0",
            Statistics=StatisticsManager(),
            to_DIMACS_time=None,
            tool_name=tool_name,
            tool_time=None,
            wmc_time=None,
            CNF=(None,),
            expect=None,
            log_wmc=None,
        )

    # Initialize PathSum circuit and reduction switch
    initial_state = initialize(qiskit_circuit1)
    pathsum_circuit = initial_state
    reduction_enabled = method != "wmc_only"
    pathsum_circuit.set_reduction_switch(reduction_enabled)
    qubit_num = initial_state.num_qubits

    l1 = len(qiskit_circuit1.data)
    l2 = len(qiskit_circuit2.data)

    gates1 = get_gates(qiskit_circuit1)
    gates2 = get_gates(qiskit_circuit2)

    set_safe_memory_limit()
    # SIGALRM and ITIMER_REAL belong to the entire process, not QuPRS.
    # If an embedding application (or an outer nested check) has an active
    # timer, leave BOTH its handler and its countdown entirely untouched.
    # The solver subprocess still has its independent monotonic deadline.
    use_alarm = (
        hasattr(signal, "SIGALRM")
        and hasattr(signal, "getitimer")
        and threading.current_thread() is threading.main_thread()
        and signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    )
    previous_alarm_handler = None
    if use_alarm:
        previous_alarm_handler = signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(timeout)

    rr_evidence_token = begin_rr_approximation_tracking()
    try:
        to_DIMACS_time = None
        tool_time = None
        wmc_time = None
        CNF = (None,)
        log_wmc = None
        expect = None
        wmc_numerical_verdict = None
        wmc_solver_invoked = False
        wmc_precision_reason = None
        wmc_printed_verdict = None
        wmc_print_resolution_distance = None
        wmc_numeric_model_bound = None

        # Run the selected strategy to build the PathSum circuit
        pathsum_time = f">{timeout}"
        # Hybrid and RR-only run the identical tolerance-aware reduction
        # during gate processing, not an extra reduction on the final state.
        with scoped_rr_tolerance(rr_tolerance):
            if safe_mode:
                elapsed_so_far = time.time() - start_time
                remaining_time = max(1, int(timeout - elapsed_so_far))
                pathsum_circuit = strategy_obj.safe_run(
                    pathsum_circuit, gates1, gates2, timeout=remaining_time
                )
            else:
                pathsum_circuit = strategy_obj.run(pathsum_circuit, gates1, gates2)
        # The public check_equivalence path builds the two-circuit miter
        # directly, without calling build_circuit. Inject the Qiskit numeric
        # scalar exactly once: ket(source1) - bra(source2), after the gate
        # strategy and before RR *or* WMC inspect the same residual PathSum.
        relative_cycles = (
            _qiskit_global_phase_cycles(qiskit_circuit1)
            - _qiskit_global_phase_cycles(qiskit_circuit2)
        )
        pathsum_circuit = _add_global_phase_cycles(pathsum_circuit, relative_cycles)
        pathsum_time = round(time.time() - start_time, 3)
        progress = f"{strategy_obj.count}/{l1 + l2}"

        # RR-only and Hybrid share this complete, tolerance-reduced PathSum.
        # If RR cannot decide, Hybrid passes this same residual to WMC.
        rr_view = pathsum_circuit
        # Reduction rules check (if enabled)
        if method != "wmc_only":
            if rr_view.f == initial_state.f:
                if rr_view.P == initial_state.P:
                    equivalent = "equivalent"
                P_free_symbols = rr_view.P.free_symbols
                # check_P_symbol = tuple(
                #     filter(lambda x: x.name in rr_view.f.bits, P_free_symbols)
                # )
                scalar = None
                if P_free_symbols and len(rr_view.pathvar) == 0:
                    scalar = _rr_rational_diagonal_phase(
                        rr_view.P, rr_view.bits, rr_tolerance
                    )
                    if scalar is not None:
                        record_rr_approximation()
                if len(P_free_symbols) == 0 or scalar is not None:
                    # Phase coefficients are in cycles; compare wrapped radians.
                    phase_value = rr_view.P if scalar is None else scalar
                    cycles = float(phase_value.evalf()) % 1.0
                    phase = (cycles * math.tau) % math.tau
                    phase_is_within_tolerance = (
                        min(phase, math.tau - phase) < wmc_phase_tolerance
                    )
                    equivalent = (
                        "equivalent" if phase_is_within_tolerance
                        else "equivalent*"
                    )
                else:
                    # A fully reduced, path-variable-free diagonal with a
                    # nonzero controlled phase is a RR-only counterexample
                    # *after* configured local RR tolerance has been applied.
                    # Hybrid still retains its independent distance criterion.
                    equivalent = (
                        "not_equivalent"
                        if method == "reduction_rules"
                        and len(rr_view.pathvar) == 0
                        else "unknown"
                    )
            elif len(rr_view.pathvar) == 0:
                # Strict non-equality alone does not establish D > epsilon.
                equivalent = ("not_equivalent" if method == "reduction_rules"
                              else "unknown")
            else:
                equivalent = "unknown"

        # No strict replay or replacement residual: WMC consumes precisely
        # the PathSum left by the configured RR rules. Numerical warnings
        # report approximation provenance without changing the verdict.
        pathsum_time = round(time.time() - start_time, 3)

        # Preserve the published hybrid algorithm: WMC consumes the final
        # RR residual only when reduction itself remains inconclusive.
        # Diagnostic tolerance events do not override RR's verdict.
        if method == "wmc_only" or (
            method == "hybrid" and equivalent == "unknown"
        ):
            _warn_hybrid_approximate_rr_wmc(
                method, True,
                rr_approximation_used() or bool(getattr(
                    pathsum_circuit._stats, "rr_approximation_used", False
                )),
            )
            from QuPRS.interface.ps2wmc import run_wmc, to_DIMACS

            current_elapsed = time.time() - start_time
            if current_elapsed >= timeout:
                raise VerificationTimeout("Timeout before WMC")
            if use_alarm:
                signal.alarm(int(timeout - current_elapsed + 1))
            temp_name = None
            try:
                to_DIMACS_time = f">{timeout - pathsum_time}"
                log_wmc = None
                theta = None
                expect = pathsum_circuit.num_qubits + pathsum_circuit.num_pathvar / 2
                import os
                import tempfile

                # Convert PathSum to CNF (DIMACS format)
                to_DIMACS_start_time = time.time()
                with tempfile.NamedTemporaryFile(
                    delete=False, suffix=".cnf"
                ) as temp_file:
                    temp_name = temp_file.name
                    CNF = to_DIMACS(pathsum_circuit, temp_name, tool_name=tool_name)
                to_DIMACS_time = round(time.time() - to_DIMACS_start_time, 3)

                # An unweighted CNF composed entirely of tautologies has
                # exactly 2**(CNF variables) models. When this equals the
                # trace normalization, no floating solver can improve the
                # already exact count. This is a CNF proof, not an RR fallback.
                from QuPRS.utils.precision_count import (
                    classify_observed_distance, approximate_printed_log2,
                    exactly_count_unweighted_tautology,
                )
                twice = int(round(2 * expect))
                if exactly_count_unweighted_tautology(CNF, twice):
                    equivalent = "equivalent"
                    wmc_precision_reason = "analytic_unweighted_tautology"
                    wmc_solver_invoked = False
                    wmc_printed_verdict = None
                    wmc_numerical_verdict = None
                    log_wmc = expect
                    tool_time = None
                    wmc_time = to_DIMACS_time
                else:
                    tool_time = f">{timeout - pathsum_time - to_DIMACS_time}"
                    tool_start_time = time.time()
                    wmc_solver_invoked = True
                    counted = run_wmc(
                        temp_name, tool_name,
                        timeout=max(0.0, deadline - time.monotonic()),
                        preserve_count=True,
                        precision_digits=(90 if gpmc_precision_digits == 90 else None)
                        if tool_name == "gpmc" else None,
                    )
                    equivalent, evidence = classify_observed_distance(
                        counted, twice, approximate_distance_tolerance,
                        wmc_phase_tolerance,
                        ganak_point_estimate=(tool_name == "ganak"),
                    )
                    wmc_printed_verdict = evidence.status
                    if tool_name == "ganak":
                        from QuPRS.utils.precision_count import ganak_print_resolution_distance
                        wmc_print_resolution_distance = ganak_print_resolution_distance(
                            counted, twice, approximate_distance_tolerance,
                        )
                        _warn_ganak_print_resolution(
                            tool_name, wmc_print_resolution_distance,
                            approximate_distance_tolerance,
                        )
                    wmc_precision_reason = (
                        "ganak_point_estimate_resolution_limited"
                        if tool_name == "ganak"
                        and evidence.reason == "insufficient_printed_resolution"
                        else tool_name + "_printed_uncertified_" + evidence.reason
                    )
                    log_wmc = approximate_printed_log2(counted)
                    tool_time = round(time.time() - tool_start_time, 3)
                    # Preserve the numeric verdict as an observation. It is not
                    # an independent proof of source-exact equivalence.
                    wmc_numerical_verdict = equivalent
                    wmc_time = tool_time + to_DIMACS_time
            finally:
                # Always clean up the CNF even on solver timeout/error or
                # malformed output. Full CNF retention is not the default.
                if temp_name and os.path.exists(temp_name):
                    os.remove(temp_name)
                if use_alarm:
                    signal.alarm(0)
        Time = round(time.time() - start_time, 3)

    except (VerificationTimeout, SolverTimeout):
        Time = f">{timeout}"
        equivalent = "Timeout"
        progress = f"{strategy_obj.count}/{l1 + l2}"
        if use_alarm:
            signal.alarm(0)
    except MemoryError:
        Time = round(time.time() - start_time, 3)
        if pathsum_time == f">{timeout}":
            pathsum_time = Time
        equivalent = "MemoryOut"
        progress = f"{strategy_obj.count}/{l1 + l2}"
        if use_alarm:
            signal.alarm(0)
    except Exception as e:
        if use_alarm:
            signal.alarm(0)
        raise e
    finally:
        rr_approximation_evidence = finish_rr_approximation_tracking(rr_evidence_token)
        if use_alarm:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous_alarm_handler)

    # Return result as a dataclass object
    Result = EquivalenceCheckResult(
        # Circuit information
        qubit_num=qubit_num,
        gate_num=l1,
        gate_num2=l2,
        # Method and strategy
        method=method,
        strategy=strategy,
        # Result
        equivalent=equivalent,
        verification_time=Time,
        pathsum_time=pathsum_time,
        final_pathsum=pathsum_circuit,
        progress=progress,
        Statistics=pathsum_circuit._stats,
        # If method runs WMC, then to_DIMACS_time and tool_time are not None
        to_DIMACS_time=to_DIMACS_time,
        tool_name=tool_name,
        tool_time=tool_time,
        wmc_time=wmc_time,
        CNF=CNF,
        expect=expect,
        log_wmc=log_wmc,
        wmc_numerical_verdict=wmc_numerical_verdict,
        wmc_solver_invoked=wmc_solver_invoked,
        wmc_precision_reason=wmc_precision_reason,
        wmc_printed_verdict=wmc_printed_verdict,
        wmc_print_resolution_distance=wmc_print_resolution_distance,
        wmc_numeric_model_bound=wmc_numeric_model_bound,
        rr_approximate=(
            (rr_approximation_evidence
             or bool(getattr(pathsum_circuit._stats, "rr_approximation_used", False)))
            and equivalent in ("equivalent", "equivalent*")
            and not wmc_solver_invoked
            and method != "wmc_only"
        ),
        approximate_distance_tolerance=approximate_distance_tolerance,
        wmc_phase_tolerance=wmc_phase_tolerance,
    )
    return Result


@dataclass(repr=False)
class EquivalenceCheckResult:
    """
    Dataclass for storing the result of quantum circuit equivalence checking.

    Attributes:
        qubit_num (int): Number of qubits in the circuit.
        gate_num (int): Number of gates in the first circuit.
        gate_num2 (int): Number of gates in the second circuit.
        method (str): Verification method used.
        strategy (str): Strategy used for gate handling.
        equivalent (str): Result of the equivalence check.
        verification_time (float): Total verification time in seconds.
        pathsum_time (float): Time spent on PathSum computation.
        final_pathsum (PathSum): Final PathSum circuit object.
        Statistics (StatisticsManager): Statistics for the computation.
        progress (str): Progress string (e.g., "N/M").
        to_DIMACS_time (Optional[float]): Time for CNF conversion.
        tool_name (Optional[str]): Name of the WMC tool used (if applicable).
        tool_time (Optional[float]): Time for weighted model counting.
        wmc_time (Optional[float]): Total WMC time.
        CNF (Optional[str]): CNF representation (if generated).
    """

    # Circuit information
    qubit_num: int
    gate_num: int
    gate_num2: int
    # Method and strategy
    method: str
    strategy: str
    # Result
    equivalent: str
    verification_time: float | str
    pathsum_time: float | str
    final_pathsum: PathSum
    Statistics: StatisticsManager
    progress: str = "0/0"
    # If method runs WMC, then to_DIMACS_time and tool_time are not None
    to_DIMACS_time: Optional[float] = None
    tool_name: Optional[str] = None
    tool_time: Optional[float | str] = None
    wmc_time: Optional[float | str] = None
    CNF: Optional[str] = None
    expect: Optional[float] = None
    log_wmc: Optional[float] = None
    # Numerical solver verdict is diagnostic, not an exact-equivalence proof.
    wmc_numerical_verdict: Optional[str] = None
    # Numerical GPMC error-model diagnostics; NOT a formal proof certificate.
    wmc_precision_reason: Optional[str] = None
    wmc_printed_verdict: Optional[str] = None
    # Ganak's observed normalized printed-output granularity, if coarser
    # than the requested projective-distance tolerance; not a solver bound.
    wmc_print_resolution_distance: Optional[float] = None
    wmc_numeric_model_bound: Optional[str] = None
    approximate_distance_tolerance: Optional[float] = None
    # For Rust WMC: distinguish an actual solver process from an analytic shortcut.
    wmc_solver_invoked: Optional[bool] = None
    # True when an accepted RR verdict relied on a tolerance-dependent
    # phase reduction or native conservative residual-phase bound.
    rr_approximate: bool = False
    # Effective thresholds recorded for reproducible numerical verdicts.
    wmc_phase_tolerance: float | None = None

    @staticmethod
    def _fmt(val: float | str | None) -> str:
        """
        Unified formatting logic:
        1. If the value is a number (float/int) -> format to .3f (without unit)
        2. If the value is None -> return 'N/A'
        3. If the value is something else (e.g., error string)
            -> return the original string
        """
        if val is None:
            return "N/A"
        if isinstance(val, (int, float)):
            return f"{val:.3f}"
        return str(val)

    def __repr__(self) -> str:
        class_name = self.__class__.__name__

        return (
            f"{class_name}(result={self.equivalent}, "
            f"method={self.method}, "
            f"time={self._fmt(self.verification_time)}s)"
        )

    def __str__(self) -> str:
        f = self._fmt
        lines = [
            "Equivalence Check Result",
            "-----------circuit information---------",
            f"  Qubits: {self.qubit_num}",
            f"  Gates:  {self.gate_num}",
            f"  Gates2: {self.gate_num2}",
            "-----------method and strategy---------",
            f"  Method: {self.method}",
            f"  Strategy: {self.strategy}",
            "-----------result----------------------",
            f"  Equivalent: {self.equivalent}",
            "-----------verification time-----------",
            f"  PathSum Time:   {f(self.pathsum_time)} s",
            f"  to_DIMACS Time: {f(self.to_DIMACS_time)} s",
            f"  tool Time:      {f(self.tool_time)} s",
            f"  wmc Time:       {f(self.wmc_time)} s",
            f"  Total Time:     {f(self.verification_time)} s",
            "-----------final pathsum circuit-------",
            f"  {self.final_pathsum}",
            "-----------statistics------------------",
            f"  {self.Statistics}",
            "-----------progress--------------------",
            f"  {self.progress}",
            "-----------CNF------------------------",
            f"  {self.CNF if self.CNF is not None else 'N/A'}",
            "-----------expect---------------------",
            f"  {self.expect if self.expect is not None else 'N/A'}",
            "-----------log_wmc--------------------",
            f"  {self.log_wmc if self.log_wmc is not None else 'N/A'}",
            "-----------tool name------------------",
            f"  {self.tool_name if self.tool_name is not None else 'N/A'}",
        ]
        return "\n".join(lines)
