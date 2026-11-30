#!/usr/bin/env python3
"""Collect external source candidates for fixed QuPRS wheel evidence, not approval.

No solver builds, no release upload. Missing provenance remains explicitly open.
The eight Ganak revisions were read from each of the four actual binary members.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

REPOS = [
    ("PhysicsQoo/GPMC", "93cae8dbf2da967e34fea8b7f40bc8f98362e2e0", "7ff2197086761ecba43baea187e929370ec7a6c3"),
    ("meelgroup/ganak", "b4ca02f78301aadeb7fa9acb5ed1524dc3fa0281", "2d40fe1ac2668bd4a48a49ef038dbb51a3120a72"),
    ("meelgroup/arjun", "3485f8d3c448b05baa6ce4eda4f0ecafee3dd9f8", "1b73b09f49e6343e9a39070e3a03392398151f58"),
    ("msoos/cryptominisat", "03954f7f7815ea3984774c95a66e7c224cd25952", "2abf870d9f38ff66500081ca3674ccded3351978"),
    ("meelgroup/ApproxMC", "ccbadb1cc2a365d98b6844dcbb1c00efa2f81470", "e240dad688bb3497c12a74643a4780f59469b40b"),
    ("meelgroup/treedecomp", "0495b40c220b0b97a0d7c8e8d86480b4060476a8", "4f7a95557967dd8efb9387074c8982a99bfa3c18"),
    ("meelgroup/cadiback", "445ddc2f2b5e54421af64e0652c2eb8444175322", "b1177a59bba111511a5425a65923920220ff55e4"),
    ("meelgroup/cadical", "818c9562f114b315a9246ced943b66b60b38e8fb", "97cc88b49c8ec13f8032305ef95da8737014a574"),
    ("meelgroup/SBVA", "bf157b1fea71c155251d2991b5fe0de37c57efba", "194afc0b71f7c40b2cd9b123f9f347949568356c"),
]
BREW_REV = "8b7c1ff6c8b27a9bca3c3444ab2279751fe933b3"
DOWNLOADS = [
    ("gmp-6.3.0.tar.xz", "https://ftpmirror.gnu.org/gmp/gmp-6.3.0.tar.xz", "a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898", None),
    ("mpfr-4.2.2.tar.xz", "https://ftpmirror.gnu.org/mpfr/mpfr-4.2.2.tar.xz", "b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01", None),
    ("flint-3.2.0-rc1.tar.gz", "https://github.com/flintlib/flint/releases/download/v3.2.0-rc1/flint-3.2.0-rc1.tar.gz", None, 8374279),
    ("zlib-1.3.1.tar.gz", "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz", None, 1512791),
    ("gmp-6.1.2-11.el8.src.rpm", "https://ftp.gwdg.de/pub/linux/almalinux-vault/8/BaseOS/Source/Packages/gmp-6.1.2-11.el8.src.rpm", None, 2428850),
    ("mpfr-3.1.6-1.el8.src.rpm", "https://ftp.gwdg.de/pub/linux/almalinux-vault/8/BaseOS/Source/Packages/mpfr-3.1.6-1.el8.src.rpm", None, 1153647),
]
TREE = "6a051ee261211ceef1bcbc41d6d29939dccec734"
WHEELS = {
    "linux-x64": "3c5d2f45a7004465f5c8dade599efcc554cd890f2f8f8906856a058d5f39ed1c",
    "linux-arm64": "81349651ad4304893ac2714b7b29fad44e364266f566160a2a83a456a6fa4ebd",
    "macos-arm64": "5380c061da4fb8e413fa0fe8d1d1a7ec3587f4d0198807a5a8d979beda8a62f7",
    "macos-intel": "f0e9315162f70093c894af13162bfe5e56fb8792241b1bdec63bbbdcea5d98c0",
}


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=180).strip()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(url, dest):
    subprocess.run(["curl", "-fL", "--retry", "2", "--connect-timeout", "20",
                    "--max-time", "120", "-o", str(dest), url], check=True)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def collect_repo(out, repo, revision, tree):
    with tempfile.TemporaryDirectory() as tmp:
        run("git", "init", "-q", tmp)
        run("git", "-C", tmp, "fetch", "--depth=1", "https://github.com/" + repo + ".git", revision)
        require(run("git", "-C", tmp, "rev-parse", "FETCH_HEAD") == revision, "revision mismatch")
        require(run("git", "-C", tmp, "rev-parse", "FETCH_HEAD^{tree}") == tree, "tree mismatch")
        name = repo.replace("/", "-") + "-" + revision + ".tar.gz"
        dest = out / name
        run("git", "-C", tmp, "archive", "--format=tar.gz", "--prefix=" + repo.split("/")[-1] + "/",
            "--output=" + str(dest), "FETCH_HEAD")
        links = [line for line in run("git", "-C", tmp, "ls-tree", "-r", "FETCH_HEAD").splitlines()
                 if line.startswith("160000 ")]
        return {"repository": repo, "revision": revision, "tree": tree, "archive": name,
                "sha256": sha(dest), "gitlinks_not_in_archive": links}


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    result = {"schema": 1, "status": "EXTERNAL_SOURCE_CANDIDATE_ONLY",
              "tree": TREE, "wheel_sha256": WHEELS, "repos": [], "downloads": [],
              "ubuntu_sources": [], "errors": [], "distribution_authorized": False,
              "pending": ["exact historical Homebrew bottle recipe receipts",
                          "AlmaLinux RPM signature and binary package identity review",
                          "Ganak static Linux toolchain and zlib package provenance",
                          "historical FLINT/zlib archive digests not recorded in upstream release",
                          "build-required gitlinks and dependency license review",
                          "publication binding and owner approval"]}
    def attempt(label, fn):
        try:
            fn()
            print("COLLECTED", label, flush=True)
        except Exception as exc:
            result["errors"].append({"component": label, "error": str(exc)})
            print("INCOMPLETE", label, str(exc), flush=True)
    for repo, revision, tree in REPOS:
        attempt(repo, lambda repo=repo, revision=revision, tree=tree:
                result["repos"].append(collect_repo(out, repo, revision, tree)))
    for name, url, expected, size in DOWNLOADS:
        def acquire():
            dest = out / name
            download(url, dest)
            require(size is None or dest.stat().st_size == size, "size mismatch")
            require(expected is None or sha(dest) == expected, "source hash mismatch")
            row = {"name": name, "url": url, "sha256": sha(dest),
                   "expected_sha256": expected, "size": dest.stat().st_size,
                   "historical_identity_verified": False}
            if name.endswith(".rpm"):
                row["rpm_metadata"] = run("rpm", "-qp", "--qf", "%{NAME} %{VERSION}-%{RELEASE} %{VENDOR} %{ARCH}", str(dest))
                require(row["rpm_metadata"].split()[0] in ("gmp", "mpfr"), "RPM metadata mismatch")
            result["downloads"].append(row)
        attempt(name, acquire)
    for name, path, blob in [("gmp.rb", "Formula/g/gmp.rb", "db043d22aeddf6ab561c111c640f3fe28385658f"),
                              ("mpfr.rb", "Formula/m/mpfr.rb", "8fe4e6fc4335eafd544a0a4bc96271dfce21af90")]:
        def formula():
            dest = out / name
            download("https://raw.githubusercontent.com/Homebrew/homebrew-core/" + BREW_REV + "/" + path, dest)
            require(run("git", "hash-object", str(dest)) == blob, "formula blob mismatch")
            result["downloads"].append({"name": name, "sha256": sha(dest), "revision": BREW_REV, "git_blob": blob})
        attempt(name, formula)
    for spec in ("gmp=2:6.3.0+dfsg-2ubuntu6.1", "mpfr4=4.2.1-1build1.1"):
        def ubuntu():
            folder = out / ("ubuntu-" + spec.split("=")[0])
            folder.mkdir()
            run("apt-get", "source", "--download-only", spec, cwd=folder)
            files = sorted(p for p in folder.iterdir() if p.is_file())
            require(any(p.suffix == ".dsc" for p in files) and len(files) >= 2, "source files absent")
            result["ubuntu_sources"].append({"spec": spec, "files": {p.name: sha(p) for p in files}})
        attempt(spec, ubuntu)
    result["status"] = "EXTERNAL_SOURCE_COLLECTION_INCOMPLETE" if result["errors"] else "EXTERNAL_SOURCE_CANDIDATE_ONLY"
    (out / "source-candidate.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["status"], flush=True)
    if result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
