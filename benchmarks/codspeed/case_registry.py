"""One source for CodSpeed case identity. Benchmarks keep their existing IDs.

The legacy 32 are owned by test/_benchmark_cases.py and must not be renamed;
this registry owns the separate solver and exploratory case tables.
History from TACAS26 only ranks candidates, never supplies current timings.
"""
from __future__ import annotations
from dataclasses import dataclass

NATIVE_IDS = (
    "native_rr_tolerance[0.0000000001]", "native_rr_tolerance[0.00000001]",
    "native_rr_tolerance[0]", "phase_clifford_add", "phase_clifford_sub",
    "phase_decimal_add", "phase_decimal_scale", "phase_decimal_sub",
    "phase_symbolic_add", "rr_hh_pipeline", "rr_nonclifford_pipeline",
    "phase_decimal_hash_repeated", "phase_decimal_hash_unique",
    "phase_decimal_hash_mixed",
    "wmc_trace_cnf_unweighted",
    "wmc_trace_f64_repeated",
    "wmc_trace_f64_unique",
    "wmc_trace_mpfr96_repeated",
    "wmc_trace_mpfr96_unique",
    "wmc_trace_mpfr192_repeated",
    "wmc_trace_mpfr192_unique",
    "wmc_dimacs_mpfr96_unique",
    "rr_elim_direct", "rr_hh_direct", "rr_omega_direct",
    "q261_rr_ghz32_positive", "q261_rr_graphstate16_positive",
    "q261_rr_qft16_positive", "q261_rr_qpeexact8_positive",
    "q261_rr_vqe4_positive",
)

LEGACY_CASE_COUNT = 32
LEGACY_SHARD_COUNT = 5
LEGACY_IDENTITY_SHA256 = "7eb82617bf092c81c6a6bde6e8cd05cec9bab71879f17b2bf315c9c420c7c8ed"

# (case_id, QASM, strategy, solver, reverse, backend).
# Identifiers frozen: never retroactively change CodSpeed baselines.
WALLTIME_CASES = (
    ("vqe4_gpmc", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", "gpmc", False, "rust"),
    ("qft16_gpmc", "qft_nativegates_ibm_qiskit_opt0_16.qasm", "proportional", "gpmc", True, "rust"),
    ("qaoa7_gpmc", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", "gpmc", False, "rust"),
    ("vqe4_ganak", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", "ganak", False, "rust"),
    ("grover4_ganak", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", "ganak", True, "rust"),
    ("vqe4_gpmc_python", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", "gpmc", False, "python"),
    ("vqe4_ganak_python", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", "ganak", False, "python"),
)
WALLTIME_CASE_IDS = frozenset(row[0] for row in WALLTIME_CASES)
# Preserve all seven original paired IDs; add only science-verified QASM261
# Random_Rotation genuine negatives (QOO-160).
QASM261_WALLTIME_CASES = (
    ("q261_qft16_negative", "qft_nativegates_ibm_qiskit_opt0_16.qasm",
     "proportional", "gpmc", True, "rust"),
    ("q261_qaoa7_negative", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm",
     "proportional", "gpmc", False, "rust"),
    # Additive method-axis identity, distinct from the original nine Hybrid
    # paired cases. Same QASM261 Random_Rotation source and 90-digit GPMC
    # contract on both base/HEAD; proved with research CodSpeed #41616965305.
    ("q261_qaoa7_negative_wmconly", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm",
     "proportional", "gpmc", False, "rust", "wmc_only"),
)
QASM261_WALLTIME_CASE_IDS = frozenset(row[0] for row in QASM261_WALLTIME_CASES)
QASM261_WMC_ONLY_CASE_IDS = frozenset(row[0] for row in QASM261_WALLTIME_CASES if len(row) == 7 and row[6] == "wmc_only")
ALL_WALLTIME_CASES = WALLTIME_CASES + QASM261_WALLTIME_CASES
ALL_WALLTIME_CASE_IDS = WALLTIME_CASE_IDS | QASM261_WALLTIME_CASE_IDS
GANAK_PRECISION_LIMIT_CASES = {
    "grover4_ganak": "grover4",
    "vqe4_ganak": "vqe4",
    "vqe4_ganak_python": "vqe4",
}

# (case_id, QASM, strategy, reverse, solver, backend).
# Distinct from legacy subprocess-excluded CPU Simulation.
SOLVER_CPU_CASES = (
    ("vqe4-gpmc-rust", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False, "gpmc", "rust"),
    ("vqe4-gpmc-python", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False, "gpmc", "python"),
    ("grover4-gpmc-rust", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True, "gpmc", "rust"),
    ("qft16-gpmc-rust", "qft_nativegates_ibm_qiskit_opt0_16.qasm", "proportional", True, "gpmc", "rust"),
    ("qft16-ganak-rust", "qft_nativegates_ibm_qiskit_opt0_16.qasm", "proportional", True, "ganak", "rust"),
    ("qaoa7-gpmc-rust", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False, "gpmc", "rust"),
    ("qaoa7-ganak-python", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False, "ganak", "python"),
)
PYTHON_CORE_CASE_IDS = (
    "anf_target_absent", "anf_target_present",
    "hh_pair_match", "elim_candidate", "elim_no_candidate",
)
CROSS_CIRCUITS = (
    ("vqe4", "vqe_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", False),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm", "proportional", True),
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm", "proportional", False),
    ("qft16", "qft_nativegates_ibm_qiskit_opt0_16.qasm", "proportional", True),
    ("graphstate16", "graphstate_nativegates_ibm_qiskit_opt0_16.qasm", "naive", False),
    ("ghz32", "ghz_nativegates_ibm_qiskit_opt0_32.qasm", "straightforward", True),
)
CROSS_METHOD_CASES = tuple(
    (f"{name}_{solver}_{backend}", filename, strategy, reverse, solver, backend)
    for name, filename, strategy, reverse in CROSS_CIRCUITS
    for solver in ("gpmc", "ganak") for backend in ("rust", "python")
)
CROSS_METHOD_CPU_IDS = frozenset({
    "vqe4_gpmc_rust", "vqe4_ganak_rust",
    "qaoa7_gpmc_rust", "qaoa7_ganak_rust",
})
CROSS_INSTRUMENT_MATCH = {
    "vqe4_gpmc": "vqe_nativegates_ibm_qiskit_opt0_4.qasm",
    "qaoa7_gpmc": "qaoa_nativegates_ibm_qiskit_opt0_7.qasm",
    "qft16_gpmc": "qft_nativegates_ibm_qiskit_opt0_16.qasm",
}

@dataclass(frozen=True)
class PilotCase:
    id: str
    qasm: str
    strategy: str = "proportional"
    reverse: bool = False
    backend: str = "rust"
    solver: str = "gpmc"
    method: str = "hybrid"
    # These are hard pilot caps, not accepted production timeouts.
    solver_timeout_s: int = 15
    watchdog_s: int = 24
    expected_verdict: str = "equivalent_or_phase"
    expected_solver_invoked: bool | None = None
    # Explicit positive (transpiled) or negative (Random_Rotation) QASM pair.
    pair_variant: str = "transpiled"

# Pilot tests DIFFERENT circuit classes; stage is observed, not forced.
# Candidate is not promoted to nightly or every-PR on historical timing alone.
PILOT_CASES = (
    PilotCase("ghz64", "ghz_nativegates_ibm_qiskit_opt0_64.qasm", "straightforward"),
    PilotCase("graphstate32", "graphstate_nativegates_ibm_qiskit_opt0_32.qasm", "naive"),
    PilotCase("qpeexact8", "qpeexact_nativegates_ibm_qiskit_opt0_8.qasm"),
    PilotCase("qpeinexact8", "qpeinexact_nativegates_ibm_qiskit_opt0_8.qasm"),
    PilotCase("qnn4", "qnn_nativegates_ibm_qiskit_opt0_4.qasm"),
    PilotCase("qwalk3", "qwalk-noancilla_nativegates_ibm_qiskit_opt0_3.qasm"),
    PilotCase("wstate4", "wstate_nativegates_ibm_qiskit_opt0_4.qasm"),
    PilotCase("vqe8", "vqe_nativegates_ibm_qiskit_opt0_8.qasm"),
)

# A separate paper-grounded gap screen; the existing eight IDs never change.
# Historical paper seconds are difficulty priors, not current CodSpeed timings.
# Each candidate is bounded and opt-in; no run equals a verdict certificate.
PAPER_GAP_PILOT_CASES = (
    PilotCase("graphstate64_positive",
              "graphstate_nativegates_ibm_qiskit_opt0_64.qasm", "naive"),
    PilotCase("qaoa11_positive",
              "qaoa_nativegates_ibm_qiskit_opt0_11.qasm"),
    PilotCase("qwalk4_positive",
              "qwalk-noancilla_nativegates_ibm_qiskit_opt0_4.qasm"),
    PilotCase("qwalk4_negative",
              "qwalk-noancilla_nativegates_ibm_qiskit_opt0_4.qasm",
              expected_verdict="not_equivalent", pair_variant="random_rotation"),
    PilotCase("qpeinexact20_positive",
              "qpeinexact_nativegates_ibm_qiskit_opt0_20.qasm"),
    PilotCase("qpeinexact20_negative",
              "qpeinexact_nativegates_ibm_qiskit_opt0_20.qasm",
              expected_verdict="not_equivalent", pair_variant="random_rotation"),
    PilotCase("qnn8_positive",
              "qnn_nativegates_ibm_qiskit_opt0_8.qasm"),
)

# A representative two-Solver-invoked versus two-RR-terminated repeatability
# matrix, selected from the bounded eight-case evidence. This is an opt-in
# study, NEVER a replacement for the canonical 32 and five shards.
REPEATABILITY_EXPECTATIONS = {
    "qnn4": ("equivalent*", True),
    "vqe8": ("equivalent", True),
    "qpeexact8": ("equivalent*", False),
    "wstate4": ("equivalent*", False),
}
REPEATABILITY_CASES = tuple(
    case for case in PILOT_CASES if case.id in REPEATABILITY_EXPECTATIONS
)


# Shared native and optional Python matrix inventory; keep historical IDs.
RAWMOCS_MATRIX_SHORT = (
    ("t1_neq", None, "Difference", False, "wmc_only", "not_equivalent"),
    ("hh1_eq", None, "Difference", False, "wmc_only", "equivalent"),
    ("vqe4", "vqe_nativegates_ibm_qiskit_opt0_4.qasm",
     "proportional", False, "hybrid", "positive"),
    ("grover4", "grover-noancilla_nativegates_ibm_qiskit_opt0_4.qasm",
     "proportional", True, "hybrid", "positive"),
)
RAWMOCS_MATRIX_LONG = (
    ("qaoa7", "qaoa_nativegates_ibm_qiskit_opt0_7.qasm",
     "proportional", False, "hybrid", "positive"),
    ("qft16", "qft_nativegates_ibm_qiskit_opt0_16.qasm",
     "proportional", True, "hybrid", "positive"),
)

# A single two-qubit Grover iteration, with a phase oracle and diffusion.
# CZ and H-CX-H implement the same controlled phase. Force WMC-only so
# this small equivalent pair still exercises each actual Solver API.
_GROVER2_PREFIX = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\nh q[1];\n'
_GROVER2_MIDDLE = 'h q[0];\nh q[1];\nx q[0];\nx q[1];\n'
_GROVER2_SUFFIX = 'x q[0];\nx q[1];\nh q[0];\nh q[1];\n'
RAWMOCS_GROVER2_INPUTS = (
    _GROVER2_PREFIX + 'cz q[0],q[1];\n' + _GROVER2_MIDDLE + 'cz q[0],q[1];\n' + _GROVER2_SUFFIX,
    _GROVER2_PREFIX + 'h q[1];\ncx q[0],q[1];\nh q[1];\n' + _GROVER2_MIDDLE
    + 'h q[1];\ncx q[0],q[1];\nh q[1];\n' + _GROVER2_SUFFIX,
)
RAWMOCS_GROVER2_CASE = ("grover2", None, "Difference", False, "wmc_only", "equivalent")
RAWMOCS_MATRIX_FAIR = tuple(c for c in RAWMOCS_MATRIX_SHORT if c[0] != "grover4") + (RAWMOCS_GROVER2_CASE,)
