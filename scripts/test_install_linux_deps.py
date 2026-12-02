"""Run real POSIX shell policy with fake package commands; no network/root."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().with_name("install_linux_deps.sh")


class AptPolicyTests(unittest.TestCase):
    def run_policy(self, mode, *packages, option="--apt-packages", hosted=False, arch="arm64", variant=""):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "log"
            log.touch()

            def stub(name, body):
                path = root / name
                path.write_text("#!/bin/sh\nset -eu\n" + body)
                path.chmod(0o755)

            stub("dpkg-query", """
case "$*" in
  *'db:Status-Status'*)
    if [ "$MODE" = installed ] || [ -f "$STATE" ]; then printf installed; else exit 1; fi ;;
  *) printf 'libmpfr-dev\\t1.0\\n' ;;
esac
""")
            stub("dpkg", 'test "$1" = --print-architecture\nprintf "%s\\n" "$ARCH"\n')
            stub("timeout", 'shift 3\nexec "$@"\n')
            stub("sleep", "exit 0\n")
            stub("apt-get", """
printf '%s\\n' "$*" >> "$LOG"
official=false
for arg in "$@"; do
  case "$arg" in
    Dir::Etc::sourcelist=*)
      official=true
      cat "${arg#*=}" >> "$LOG"
      if [ "$VARIANT" = amd64v3 ]; then
        if grep -Eq '(^|[[:space:]\[])arch=' "${arg#*=}"; then
          echo "APT_VARIANT_TARGET_LOST" >&2; exit 100
        fi
      fi ;;
  esac
done
case "$*" in
  *' update '*)
    if [ "$MODE" = index-fail ] || { [ "$MODE" = fallback-index ] && [ "$official" = false ]; } || [ "$MODE" = fallback-fail ]; then exit 100; fi ;;
  *--download-only*)
    if [ "$MODE" = persistent ] || { [ "$MODE" = fallback-download ] && [ "$official" = false ]; }; then exit 100; fi
    if [ "$MODE" = transient ] && [ ! -f "$STATE.retry" ]; then touch "$STATE.retry"; exit 100; fi ;;
  *--no-download*)
    if [ "$MODE" = dpkg-fail ]; then exit 42; fi
    if [ "$MODE" != verify-fail ]; then touch "$STATE"; fi ;;
  *) exit 99 ;;
esac
""")
            env = dict(os.environ, PATH=str(root)+os.pathsep+os.environ["PATH"],
                       MODE=mode, LOG=str(log), STATE=str(root/"installed"),
                       ARCH=arch, VARIANT=variant, GITHUB_ACTIONS="true" if hosted else "false",
                       RUNNER_ENVIRONMENT="github-hosted" if hosted else "test")
            result = subprocess.run(["sh", str(SCRIPT), option, *packages],
                                    env=env, text=True, capture_output=True, timeout=10)
            return result, log.read_text().splitlines()

    def test_official_fallback_contract(self):
        # The real Ubuntu signed archive path is hosted-only. The local fake
        # package manager must not make a network call or modify host sources.
        source = SCRIPT.read_text()
        for marker in ("https://archive.ubuntu.com/ubuntu", "https://security.ubuntu.com/ubuntu",
                       "https://ports.ubuntu.com/ubuntu-ports", "signed-by=%s", "Dir::State::lists=",
                       "APT_OFFICIAL_MIRROR_FALLBACK", "ubuntu-archive-keyring.gpg"):
            self.assertIn(marker, source)
        self.assertNotIn("allow-unauthenticated", source)
        self.assertNotIn("trusted=yes", source)

    @unittest.skipUnless(Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg").is_file()
                         and 'ID=ubuntu' in Path("/etc/os-release").read_text(),
                         "signed Ubuntu archive metadata required")
    def test_hosted_official_fallback_executes_with_separate_signed_indexes(self):
        for mode in ("fallback-index", "fallback-download"):
            for arch, archive in (("arm64", "https://ports.ubuntu.com/ubuntu-ports"),
                                  ("amd64", "https://archive.ubuntu.com/ubuntu")):
                with self.subTest(mode=mode, arch=arch):
                    r, log = self.run_policy(mode, "libmpfr-dev", hosted=True, arch=arch,
                                             option="--apt-packages-no-recommends")
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertIn("APT_OFFICIAL_MIRROR_FALLBACK", r.stdout)
                    self.assertTrue(any(archive in line and "signed-by=" in line for line in log))
                    self.assertTrue(all("arch=" not in line for line in log if line.startswith("deb ")))
                    self.assertTrue(all("APT::Get::Allow-Downgrades=false" in line
                                        for line in log if " install " in line))
                    self.assertEqual(sum("--no-download" in line for line in log), 1)
                    self.assertTrue(all("APT::Install-Recommends=false" in line
                                        for line in log if " install " in line))
                    self.assertTrue(any("Dir::State::lists=" in line and " update " in line
                                        for line in log))

    @unittest.skipUnless(Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg").is_file()
                         and 'ID=ubuntu' in Path("/etc/os-release").read_text(),
                         "signed Ubuntu archive metadata required")
    def test_official_failure_does_not_install(self):
        r, log = self.run_policy("fallback-fail", "libmpfr-dev", hosted=True)
        self.assertEqual(r.returncode, 100)
        self.assertIn("APT_OFFICIAL_INDEX_FAILED: INFRASTRUCTURE_FAILURE", r.stderr)
        self.assertFalse(any("--no-download" in line for line in log))

    @unittest.skipUnless(Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg").is_file()
                         and 'ID=ubuntu' in Path("/etc/os-release").read_text(),
                         "signed Ubuntu archive metadata required")
    def test_official_fallback_preserves_configured_amd64v3_variant(self):
        # dpkg still reports amd64 on an amd64v3 runner. Explicit arch=amd64
        # loses the enabled index target, so the fake APT rejects that route.
        r, log = self.run_policy("fallback-download", "libmpfr-dev", hosted=True,
                                 arch="amd64", variant="amd64v3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("APT_OFFICIAL_MIRROR_FALLBACK", r.stdout)
        sources = [line for line in log if line.startswith("deb ")]
        self.assertTrue(sources)
        self.assertTrue(all("arch=" not in line and "signed-by=" in line for line in sources))
        self.assertTrue(all("APT::Get::Allow-Downgrades=false" in line
                            for line in log if " install " in line))

    def test_installed_skips_network(self):
        r, log = self.run_policy("installed", "libmpfr-dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log, [])

    def test_transient_download_retries_fresh_indexes(self):
        r, log = self.run_policy("transient", "libmpfr-dev")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sum(" update " in x for x in log), 2)
        self.assertEqual(sum("--download-only" in x for x in log), 2)
        self.assertEqual(sum("--no-download" in x for x in log), 1)

    def test_no_recommends_policy_preserved(self):
        r, log = self.run_policy("transient", "libmpfr-dev", option="--apt-packages-no-recommends")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(all("APT::Install-Recommends=false" in x for x in log if " install " in x))

    def test_persistent_download_failure_does_not_install(self):
        r, log = self.run_policy("persistent", "libmpfr-dev")
        self.assertEqual(r.returncode, 100)
        self.assertEqual(sum("--download-only" in x for x in log), 2)
        self.assertFalse(any("--no-download" in x for x in log))

    def test_update_failure_never_uses_stale_indexes(self):
        r, log = self.run_policy("index-fail", "libmpfr-dev")
        self.assertEqual(r.returncode, 100)
        self.assertEqual(len(log), 2)
        self.assertTrue(all(" update " in x for x in log))

    def test_dpkg_failure_preserves_exit_code_without_retry(self):
        r, log = self.run_policy("dpkg-fail", "libmpfr-dev")
        self.assertEqual(r.returncode, 42)
        self.assertEqual(sum("--no-download" in x for x in log), 1)

    def test_verification_failure_and_invalid_args(self):
        r, _ = self.run_policy("verify-fail", "libmpfr-dev")
        self.assertEqual(r.returncode, 1)
        for packages in ((), ("--allow-unauthenticated",)):
            r, log = self.run_policy("installed", *packages)
            self.assertEqual(r.returncode, 2)
            self.assertEqual(log, [])


if __name__ == "__main__":
    unittest.main()
