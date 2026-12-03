#!/usr/bin/env python3
"""Fail-closed smoke of a clean installed QuPRS wheel or sdist.

Run from outside the repository so that sources do not shadow site-packages.
"""

from __future__ import annotations

import argparse
from importlib.metadata import distribution, version
from pathlib import Path
import json
import sys

from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

import QuPRS
import QuPRS._pathsum_rust as native
from QuPRS import check_equivalence


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--require-rawmocs-native", action="store_true",
                        help="require the actual installed Rust-native solver, without Python RaWMoCS")
    args = parser.parse_args()

    package = distribution("QuPRS")
    site = Path(package.locate_file("")).resolve()
    imported = Path(QuPRS.__file__).resolve()
    native_path = Path(native.__file__).resolve()
    expected = args.expected_version
    if not (QuPRS.__version__ == version("QuPRS") == expected):
        raise AssertionError(
            f"Version mismatch: runtime={QuPRS.__version__}, metadata={version('QuPRS')}, expected={expected}"
        )
    if not imported.is_relative_to(site) or not native_path.is_relative_to(site):
        raise AssertionError(f"Not an installed package: {imported}, {native_path}, site={site}")

    # PEP 561 typing data must exist in the installed wheel or sdist
    # (source-tree presence alone is not packaging evidence).
    typing_marker = imported.parent / "py.typed"
    pathsum_stub = imported.parent / "pathsum" / "core.pyi"
    if not typing_marker.is_file() or typing_marker.read_bytes():
        raise AssertionError(f"Installed QuPRS py.typed marker missing/invalid: {typing_marker}")
    if not pathsum_stub.is_file() or not pathsum_stub.resolve().is_relative_to(site):
        raise AssertionError(f"Installed PathSum typing stub missing: {pathsum_stub}")
    import ast
    stub = ast.parse(pathsum_stub.read_text(encoding="utf-8"), filename=str(pathsum_stub))
    core_classes = {
        node.name: node for node in stub.body if isinstance(node, ast.ClassDef)
    }
    for name in ("Register", "F", "PathSum"):
        if name not in core_classes:
            raise AssertionError(f"Installed typing stub is incomplete: {name}")
    static_gates = {
        node.name for node in core_classes["PathSum"].body
        if isinstance(node, ast.FunctionDef)
    }
    if not {"h", "cx", "rz", "mcx", "CRk", "reduction"}.issubset(static_gates):
        raise AssertionError("Installed typing stub omits representative PathSum methods")

    identity = QuantumCircuit(1)
    hh = QuantumCircuit(1)
    hh.h(0)
    hh.h(0)
    inequivalent = QuantumCircuit(1)
    inequivalent.x(0)
    measurements = []

    # Source pytest owns the full circuit/solver/backend/strategy matrix.
    # Here exercise both bundled external solver entry points in the installed
    # Python backend. The native backend is exercised by the scalar probes below.
    for solver in ("ganak", "gpmc"):
        for label, circuit, should_match in (
            ("equivalent", hh, True), ("inequivalent", inequivalent, False),
        ):
            if Operator(identity).equiv(Operator(circuit)) != should_match:
                raise AssertionError(f"Qiskit Operator oracle disagrees: {label}")
            result = check_equivalence(
                identity, circuit, method="wmc_only", tool_name=solver,
                backend="python", timeout=60,
            )
            valid = (result.equivalent in {"equivalent", "equivalent*"}
                     if should_match else result.equivalent == "not_equivalent")
            if not valid or result.tool_name != solver or result.tool_time is None:
                raise AssertionError(f"Installed Python solver failed: {label}, {solver}, {result}")
            measurements.append({"case": label, "backend": "python", "solver": solver,
                                 "equivalent": result.equivalent, "tool_time": result.tool_time})

    if args.require_rawmocs_native:
        # The distribution must work before the optional Python wheel is installed.
        import importlib.util
        if importlib.util.find_spec("rawmocs") is not None:
            raise AssertionError("Native-only smoke must not rely on Python rawmocs")

    # The scalar RR/invalid-input contract is independent of the selected WMC
    # solver. Exercise the installed direct and isolated entry points once each.
    from qiskit.circuit import Parameter
    explicit_phase = QuantumCircuit(1)
    explicit_phase.global_phase = 0.25
    phased_neq = explicit_phase.copy()
    phased_neq.x(0)
    unbound = QuantumCircuit(1)
    unbound.global_phase = Parameter("phi")
    for safe_mode in (False, True):
        common = dict(tool_name="gpmc", backend="rust", timeout=60,
                      safe_mode=safe_mode, strategy="Naive")
        rr = check_equivalence(identity, explicit_phase, method="reduction_rules", **common)
        if rr.equivalent != "equivalent*" or rr.wmc_solver_invoked:
            raise AssertionError(f"Installed scalar RR label mismatch: safe={safe_mode}, {rr}")
        try:
            check_equivalence(unbound, identity, method="reduction_rules", **common)
        except ValueError as exc:
            if "bound numeric" not in str(exc) or "global_phase" not in str(exc):
                raise
        else:
            raise AssertionError("Unbound scalar phase must fail closed")

    # One isolated positive and one direct negative per actual native solver
    # cover scalar transport and both execution paths without a Cartesian replay.
    # Ganak needs the exactly representable quarter-turn used by the old smoke.
    import math
    ganak_phase = QuantumCircuit(1)
    ganak_phase.global_phase = math.pi / 2
    ganak_neq = ganak_phase.copy()
    ganak_neq.x(0)
    solvers = ("ganak", "gpmc", "rawmocs") if args.require_rawmocs_native else ("ganak", "gpmc")
    for solver in solvers:
        wmc_phase, wmc_neq = ((ganak_phase, ganak_neq)
                              if solver == "ganak" else (explicit_phase, phased_neq))
        for label, circuit, should_match, safe_mode in (
            ("explicit_scalar", wmc_phase, True, True),
            ("explicit_scalar_neq", wmc_neq, False, False),
        ):
            if Operator(identity).equiv(Operator(circuit)) != should_match:
                raise AssertionError(f"Scalar oracle mismatch: {label}")
            result = check_equivalence(
                identity, circuit, method="wmc_only", tool_name=solver,
                backend="rust", timeout=60, safe_mode=safe_mode, strategy="Naive",
            )
            valid = (result.equivalent in {"equivalent", "equivalent*"}
                     if should_match else result.equivalent == "not_equivalent")
            if not valid or result.tool_name != solver or not result.wmc_solver_invoked:
                raise AssertionError(f"Installed scalar WMC mismatch: {label}, {solver}, {result}")
            measurements.append({"case": label, "backend": "rust", "solver": solver,
                                 "safe_mode": safe_mode, "equivalent": result.equivalent,
                                 "scalar_radians": float(circuit.global_phase)})
    if float(explicit_phase.global_phase) != 0.25 or float(phased_neq.global_phase) != 0.25:
        raise AssertionError("Scalar transport mutated caller circuit")
    if args.require_rawmocs_native:
        print("QUPRS_INSTALLED_RAWMOCS_NATIVE_PASS", flush=True)
    print("QUPRS_INSTALLED_SCALAR_TRANSPORT_PASS", flush=True)

    # Exercise the *installed archive's* private Python/Rust isolation
    # files. Source-tree editable installs can conceal packaging omissions.
    isolated_files = (
        "rust_isolation.py", "rust_supervisor.py", "rust_resources.py",
        "rust_worker_bootstrap.py", "rust_worker_standalone.py",
        "rust_macos_process.py",
    )
    interface_dir = imported.parent / "interface"
    for filename in isolated_files:
        helper = interface_dir / filename
        if not helper.is_file() or not helper.resolve().is_relative_to(site):
            raise AssertionError(f"Missing installed Rust Worker helper: {helper}")

    # Positive RR already ran in both modes above. Keep the negative IPC witness.
    isolated_cases = (("inequivalent", inequivalent, "not_equivalent"),)
    for label, circuit, expected_status in isolated_cases:
        common = dict(
            backend="rust", method="reduction_rules", timeout=60,
        )
        direct = check_equivalence(identity, circuit, safe_mode=False, **common)
        isolated = check_equivalence(identity, circuit, safe_mode=True, **common)
        if (direct.equivalent != expected_status
                or isolated.equivalent != direct.equivalent):
            raise AssertionError(
                f"installed isolated Rust parity failed: {label}: "
                f"direct={direct.equivalent}, isolated={isolated.equivalent}"
            )
        measurements.append({
            "case": label, "backend": "rust_isolated",
            "equivalent": isolated.equivalent,
        })

    print(json.dumps({
        "version": expected, "python": sys.version.split()[0],
        "package": str(imported), "native": str(native_path),
        "checks": measurements,
    }, default=str, sort_keys=True))


if __name__ == "__main__":
    main()
