"""Source checks for safe, separately versioned pre-release publication."""
from pathlib import Path
import importlib.util
import unittest


ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / ".github" / "workflows" / "python-publish.yml"
ARTIFACT = ROOT / ".github" / "workflows" / "release-artifact-ci.yml"
RECONCILE = ROOT / "scripts" / "reconcile_pypi_artifacts.py"


class PrereleasePolicyTests(unittest.TestCase):
    def test_candidate_and_publisher_normalize_python_package_versions(self):
        candidate = ARTIFACT.read_text()
        publisher = PUBLISH.read_text()
        for source in (candidate, publisher):
            self.assertIn("from release_version import python_from_cargo", source)
            self.assertIn("scripts/release_version.py --kind python", source)
        self.assertIn("python_from_cargo(workspace_version)", candidate)
        self.assertIn("python_from_cargo(version)", publisher)
        self.assertIn("uses: ./.github/workflows/release-artifact-ci.yml", publisher)
        self.assertNotIn("  platform_wheels:\n", publisher)

    def test_github_prerelease_is_not_latest(self):
        source = PUBLISH.read_text()
        normal = source.split("\n  github_release:\n", 1)[1].split("\n  recover_crates_io:\n", 1)[0]
        self.assertIn("scripts/reconcile_github_release.py --directory", normal)
        self.assertIn("needs: [verify_release_ref, rust_preflight, publish, publish_crates_io]", normal)
        spec = importlib.util.spec_from_file_location("release_reconciler", ROOT / "scripts/reconcile_github_release.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # Normal sealed publication is stable-only; reject before registry I/O.
        with self.assertRaisesRegex(ValueError, "stable release tag required"):
            module.reconcile(None, "v0.18.2-rc.1", None, None)
        recovery = source.split("\n  recover_github_release:\n", 1)[1]
        self.assertIn("prerelease: ${{ contains(inputs.recover_tag, '-') }}", recovery)
        self.assertIn("make_latest: ${{ contains(inputs.recover_tag, '-') && 'false' || 'true' }}", recovery)

    def test_docker_installs_exact_locally_built_wheel(self):
        docker = (ROOT / "Dockerfile").read_text()
        self.assertEqual(docker.count('set -- /wheels/quprs-*.whl;'), 2)
        self.assertIn('pip install --no-cache-dir "${1}[dev]"', docker)
        self.assertIn('pip install --no-cache-dir "$1"', docker)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels QuPRS', docker)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels "QuPRS[dev]"', docker)

    def test_python_registry_reconciliation_uses_normalized_cargo_version(self):
        source = RECONCILE.read_text()
        self.assertIn("python_version = python_from_cargo(args.version)", source)
        self.assertIn("local_inventory(args.dist_dir, python_version)", source)
        self.assertIn("registry_inventory(python_version)", source)


if __name__ == "__main__":
    unittest.main()
