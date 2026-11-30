"""Run the real stable publication shell against local Git and fake HTTP/API.

No network or public mutation. Force failure after the promotion push, including
a command-substitution failure, and verify the exact inverse owned-tree update.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
OLD = "a" * 40
NEW = "b" * 40
MANDATORY = ("index.html", "app.js", "worker.js",
             "pkg/quprs_web_bg.wasm", "engines/gpmc.wasm")


class StableRollbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.remote = self.root / "remote.git"
        self.pages = self.root / "pages"
        self.site = self.root / "site"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.site.mkdir()
        self.git("init", "--bare", str(self.remote), repo=self.root)
        self.pages.mkdir()
        self.git("init", "-b", "gh-pages")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("remote", "add", "origin", str(self.remote))
        (self.pages / "index.html").write_text("unchanged homepage")
        (self.pages / "docs").mkdir()
        (self.pages / "docs/index.html").write_text("unchanged docs")
        self.git("add", "-A")
        self.git("commit", "-m", "initial")
        self.make_site(OLD)
        for mode in ("snapshot", "promote"):
            subprocess.run([sys.executable, str(ROOT / "scripts/web/stage-versioned-pages.py"),
                            mode, str(self.site), str(self.pages), "--tag", "v0.18.0",
                            "--sha", OLD], check=True, capture_output=True)
            self.git("commit", "-m", mode)
        self.git("push", "origin", "HEAD:gh-pages")
        self.make_site(NEW)
        (self.root / "source").symlink_to(ROOT, target_is_directory=True)
        self.env = dict(os.environ, GH_TOKEN="fixture", GITHUB_REPOSITORY="fixture/repo",
                        PAGES_BASE="https://fixture.invalid", RUNNER_TEMP=str(self.root),
                        GITHUB_STEP_SUMMARY=str(self.root / "summary"),
                        FIXTURE_REMOTE=str(self.remote), FIXTURE_ROOT=str(self.root),
                        REAL_PYTHON=sys.executable,
                        PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        self.fake("sleep", "#!/bin/sh\nexit 0\n")
        self.fake("gh", """#!/usr/bin/env python3
import json, os, subprocess, sys
args = ' '.join(sys.argv[1:])
if 'git/ref/tags/' in args:
    print('tag' if '.object.type' in args else 'c'*40)
elif 'git/tags/' in args:
    print('true' if '.verification.verified' in args else 'b'*40)
elif 'release view' in args:
    print('[false,false]')
elif 'actions/runs?' in args:
    head = subprocess.check_output(['git','--git-dir',os.environ['FIXTURE_REMOTE'],
                                    'rev-parse','refs/heads/gh-pages'],text=True).strip()
    print(json.dumps({'workflow_runs':[dict(name='pages build and deployment',
          head_branch='gh-pages',head_sha=head,status='completed',conclusion='success')]}))
else:
    raise SystemExit(99)
""")
        self.fake("curl", """#!/usr/bin/env python3
import os, subprocess, sys, urllib.parse
from pathlib import Path
args = sys.argv[1:]
url = next(a for a in args if a.startswith('https://'))
path = urllib.parse.urlparse(url).path.lstrip('/')
out = Path(args[args.index('-o')+1])
if os.environ['FAIL_MODE'] == 'alias' and path == 'playground/stable-release.json':
    raise SystemExit(22)
data = subprocess.check_output(['git','--git-dir',os.environ['FIXTURE_REMOTE'],
                                'show','refs/heads/gh-pages:'+path])
out.write_bytes(data)
""")
        # Wrapper is a shell script so the fake gh/curl shebang can use python3.
        self.fake("python3", """#!/bin/bash
set -eu
if [[ "${FAIL_MODE:-}" == substitution && "$1" == *stage-versioned-pages.py && "${2:-}" == promote ]]; then
  "$REAL_PYTHON" "$@"
  touch "$FIXTURE_ROOT/armed"
elif [[ "${FAIL_MODE:-}" == substitution && "$1" == *publish_owned_paths.py && -e "$FIXTURE_ROOT/armed" ]]; then
  rm "$FIXTURE_ROOT/armed"
  "$REAL_PYTHON" "$@"
  exit 17
else
  exec "$REAL_PYTHON" "$@"
fi
""")

    def git(self, *args, repo=None):
        return subprocess.check_output(["git", "-C", str(repo or self.pages), *args],
                                       text=True, stderr=subprocess.PIPE).strip()

    def fake(self, name, source):
        path = self.bin / name
        path.write_text(source)
        path.chmod(0o755)

    def make_site(self, sha):
        for name in MANDATORY:
            p = self.site / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(sha + name)
        (self.site / "source-sha.txt").write_text(sha + "\n")

    def run_failure(self, mode, expected_exit):
        result = subprocess.run(["bash", str(ROOT / "scripts/web/publish-stable-pages.sh"),
                                 str(self.site), str(self.pages), "v0.18.1", NEW],
                                cwd=self.root, env=dict(self.env, FAIL_MODE=mode),
                                text=True, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
        def show(path):
            return self.git("--git-dir", str(self.remote), "show", "refs/heads/gh-pages:"+path)
        self.assertEqual(show("playground/source-sha.txt"), OLD)
        self.assertEqual(json.loads(show("playground/stable-release.json"))["version"], "v0.18.0")
        self.assertEqual(show("playground/v0.18.1/source-sha.txt"), NEW)
        self.assertEqual(show("docs/index.html"), "unchanged docs")
        self.assertEqual(show("index.html"), "unchanged homepage")
        summary = (self.root / "summary").read_text()
        self.assertEqual(summary.count("Rollback tree deployed:"), 1)
        self.assertNotIn("Immutable Playground v0.18.1 and stable alias", summary)

    def test_public_alias_failure(self):
        self.run_failure("alias", 22)

    def test_failed_command_substitution_after_successful_push(self):
        self.run_failure("substitution", 17)


if __name__ == "__main__":
    unittest.main()
