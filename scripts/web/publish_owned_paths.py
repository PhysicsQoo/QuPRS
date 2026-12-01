#!/usr/bin/env python3
"""Publish a reviewed, path-scoped Git tree without replacing sibling content.

The caller must independently admit the release identity and reviewed artifact.
No checkout, force push, or rebuild is performed here.
"""
import argparse
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile


def git(repo, *args, env=None, check=True):
    return subprocess.run(
        ["git", "-C", str(repo), *args], env=env, check=check,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def out(repo, *args, env=None):
    return git(repo, *args, env=env).stdout.decode().strip()


def validate_paths(paths):
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Expected distinct owned paths")
    for path in paths:
        p = PurePosixPath(path)
        if (p.is_absolute() or p.as_posix() != path or
                any(x in (".", "..", ".git") for x in p.parts) or
                path.startswith("-") or not p.parts):
            raise ValueError(f"Invalid owned path: {path}")
    if any(a != b and b.startswith(a + "/") for a in paths for b in paths):
        raise ValueError("Overlapping owned paths")


def entries(repo, rev, paths):
    # ls-tree includes mode, object type and object ID; absent is distinct.
    return tuple(git(repo, "ls-tree", "-z", rev, "--",
                     ":(literal)" + path).stdout for path in paths)


def changed(repo, base, reviewed):
    raw = git(repo, "diff", "--name-only", "--no-renames", "-z",
              base, reviewed).stdout
    return [os.fsdecode(p) for p in raw.split(b"\0") if p]


def publish(repo, base, reviewed, paths, attempts=3):
    validate_paths(paths)
    if not 1 <= attempts <= 5:
        raise ValueError("Attempts must be between 1 and 5")
    base = out(repo, "rev-parse", "--verify", base + "^{commit}")
    reviewed = out(repo, "rev-parse", "--verify", reviewed + "^{commit}")
    if any(not any(p == a or p.startswith(a + "/") for a in paths)
           for p in changed(repo, base, reviewed)):
        raise RuntimeError("Reviewed changes escape owned paths")
    before = entries(repo, base, paths)
    desired = entries(repo, reviewed, paths)

    def fetch():
        git(repo, "fetch", "--no-tags", "origin", "refs/heads/gh-pages")
        return out(repo, "rev-parse", "FETCH_HEAD")

    for _ in range(attempts):
        latest = fetch()
        observed = entries(repo, latest, paths)
        if observed == desired:
            return latest  # exact replay; do not create an empty commit
        if observed != before:
            raise RuntimeError("Owned paths changed since review")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
            git(repo, "read-tree", latest, env=env)
            for path, old, new in zip(paths, before, desired):
                if old != new:
                    git(repo, "restore", "--staged", "--source=" + reviewed,
                        "--", ":(literal)" + path, env=env)
            tree = out(repo, "write-tree", env=env)
        if entries(repo, tree, paths) != desired:
            raise RuntimeError("Candidate tree differs from reviewed owned paths")
        if any(not any(p == a or p.startswith(a + "/") for a in paths)
               for p in changed(repo, latest, tree)):
            raise RuntimeError("Candidate changes escape owned paths")
        candidate = out(repo, "-c", "user.name=github-actions[bot]",
                        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                        "commit-tree", tree, "-p", latest,
                        "-m", "site: publish reviewed owned paths")
        # A rejected non-force push is retried only after rechecking ownership.
        result = git(repo, "push", "origin",
                     candidate + ":refs/heads/gh-pages", check=False)
        if result.returncode == 0:
            remote = fetch()
            if entries(repo, remote, paths) != desired:
                raise RuntimeError("Published owned paths differ from review")
            return remote
    raise RuntimeError("Publication retry budget exhausted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--reviewed", required=True)
    parser.add_argument("--path", action="append", required=True)
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()
    print(publish(args.repo, args.base, args.reviewed, args.path, args.attempts))


if __name__ == "__main__":
    main()
