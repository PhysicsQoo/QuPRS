"""Offline routing checks: no release assets or native builds."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts/web"))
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

    def test_deleted_pin_is_not_ignored(self):
        self.assertTrue(full_required(["scripts/web/rawmocs-release.json"]))


if __name__ == "__main__":
    unittest.main()
