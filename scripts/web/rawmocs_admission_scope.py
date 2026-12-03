"""Conservative routing for the existing RaWMoCS admission job.

Browser-only changes still run the offline pin/mirror contracts;
Website CI owns browser integration. Native/Python boundary or release
contract changes keep the full official API gate until coverage transfers.
"""
import os
import re
import subprocess
from pathlib import Path

FULL_PATHS = {
    "scripts/web/rawmocs-release.json", "scripts/web/rawmocs-release.py",
    "scripts/web/rawmocs_admission_scope.py", "scripts/web/test_rawmocs_admission_scope.py",
    "scripts/web/test_rawmocs_update_contract.py", ".github/workflows/rawmocs-version.yml",
    "rust/Cargo.lock", "rust/quprs/Cargo.lock", "rust/quprs/Cargo.toml",
    "rust/quprs/src/lib.rs", "rust/quprs/tests/rawmocs_native.rs",
    "src/QuPRS/interface/load_qiskit.py", "src/QuPRS/interface/rust_isolation.py",
    "src/QuPRS/interface/ps2wmc.py", "src/QuPRS/utils/solver_adapter.py",
    "src/QuPRS/utils/precision_count.py", "test/test_rawmocs_python_api.py",
    "test/test_default_rust_backend.py",
}


def full_required(paths):
    # Only explicitly independent paths are safe without the full gate.
    # A new/unknown dependency cannot accidentally become an offline route.
    for path in filter(None, paths):
        if path in FULL_PATHS:
            return True
        if path.startswith(("web/", "docs/")) or path == "rust/web/src/lib.rs":
            continue
        if re.fullmatch(r"\.github/workflows/[A-Za-z0-9_-]+\.ya?ml", path):
            continue
        if path in {"scripts/test_release_ready_policy.js",
                    "rust/quprs/src/wmc/count_parser_tests.rs",
                    "rust/quprs/src/wmc/repeated_precise_weight_tests.rs",
                    "rust/quprs/src/wmc/exact_unweighted_count_tests.rs",
                    "test/test_solver_failure_matrix.py"}:
            continue
        return True
    return False


def main():
    event = os.environ["EVENT"]
    full = True
    if event == "pull_request":
        try:
            base, head = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
            assert re.fullmatch(r"[0-9a-f]{40}", base) and re.fullmatch(r"[0-9a-f]{40}", head)
            assert subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip() == head
            data = subprocess.check_output(["git","diff","--name-only","--no-renames","-z",base,head])
            paths = data.decode().split("\0")
            full = full_required(paths)
        except (OSError, ValueError, AssertionError, subprocess.CalledProcessError):
            # Missing history or unverified exact HEAD is never a cheap admission.
            full = True
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as stream:
        stream.write(f"full={str(full).lower()}\n")
    print(f"RAWMOCS_ADMISSION_ROUTE full={str(full).lower()}")


if __name__ == "__main__":
    main()
