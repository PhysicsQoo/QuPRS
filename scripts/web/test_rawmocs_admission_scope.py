"""Offline routing checks: no release assets or native builds."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawmocs_admission_scope import full_required


class ScopeContract(unittest.TestCase):
    def test_web_only_is_offline(self):
        self.assertFalse(full_required(["web/index.html", "web/app.js", "rust/web/src/lib.rs"]))

    def test_pin_or_native_boundary_requires_full(self):
        for path in ("scripts/web/rawmocs-release.json", "rust/Cargo.lock",
                     "rust/quprs/src/lib.rs", "src/QuPRS/utils/solver_adapter.py"):
            with self.subTest(path=path):
                self.assertTrue(full_required(["web/index.html", path]))

    def test_admission_changes_require_full(self):
        self.assertTrue(full_required([".github/workflows/rawmocs-version.yml"]))
        self.assertTrue(full_required(["scripts/web/rawmocs_admission_scope.py"]))

    def test_unknown_or_transitive_dependency_requires_full(self):
        for path in ("pyproject.toml", "rust/quprs/src/wmc.rs",
                     "rust/python_ffi/src/lib.rs", "scripts/install_gpmc_release.py",
                     ".github/scripts/ci-impact-reuse.cjs", "test/conftest.py"):
            with self.subTest(path=path):
                self.assertTrue(full_required(["web/index.html", path]))

    def test_independent_workflow_and_policy_are_offline(self):
        self.assertFalse(full_required([".github/workflows/hosted-solver-comparison.yml",
                                        "scripts/test_release_ready_policy.js",
                                        "docs/development/notes.md"]))

    def test_independent_native_fault_fixture_is_offline(self):
        for fixture in ("rust/quprs/src/wmc/count_parser_tests.rs",
                        "rust/quprs/src/wmc/repeated_precise_weight_tests.rs",
                        "rust/quprs/src/wmc/exact_unweighted_count_tests.rs"):
            self.assertFalse(full_required([fixture, "test/test_solver_failure_matrix.py"]))
            self.assertTrue(full_required([fixture, "rust/quprs/src/wmc.rs"]))
        self.assertTrue(full_required(["rust/quprs/src/wmc/unknown.rs"]))

    def test_deleted_pin_is_not_ignored(self):
        self.assertTrue(full_required(["scripts/web/rawmocs-release.json"]))


if __name__ == "__main__":
    unittest.main()
