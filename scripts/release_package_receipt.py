"""Bind candidate package bytes to the checkout and actual consumer execution.

Receipts are evidence only. Trusted job/step status and artifact acquisition
remain independently required; this module does not authorize publication.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

from release_evidence import canonical, digest, load, require, sha


def number(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value), "invalid positive ID")
    return int(value)


def context():
    def git(revision):
        return subprocess.check_output(["git", "rev-parse", revision], text=True).strip()
    return dict(repository=os.environ["GITHUB_REPOSITORY"], run_id=number(os.environ["GITHUB_RUN_ID"]),
                run_attempt=number(os.environ["GITHUB_RUN_ATTEMPT"]), revision=git("HEAD"), tree=git("HEAD^{tree}"))


def validate_context(ctx):
    require(set(ctx) == {"repository", "run_id", "run_attempt", "revision", "tree"}, "context schema")
    require(isinstance(ctx["repository"], str) and ctx["repository"].count("/") == 1, "repository")
    require(all(type(ctx[k]) is int and ctx[k] > 0 for k in ("run_id", "run_attempt")), "run identity")
    require(all(isinstance(ctx[k], str) and re.fullmatch(r"[0-9a-f]{40}", ctx[k]) for k in ("revision", "tree")), "checkout identity")


def package(folder, kind):
    require(kind in ("wheel", "sdist"), "package kind")
    files = sorted(folder.glob("*.whl" if kind == "wheel" else "*.tar.gz"))
    require(len(files) == 1 and files[0].is_file() and not files[0].is_symlink(), "exactly one regular package required")
    p = files[0]
    with p.open("rb") as stream:
        h = hashlib.file_digest(stream, "sha256").hexdigest()
    require(p.stat().st_size > 0, "empty package")
    return dict(name=p.name, bytes=p.stat().st_size, sha256=h)


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def build(folder, kind, platform, ctx):
    validate_context(ctx)
    row = dict(schema=1, status="PACKAGE_BUILT", kind=kind, platform=platform, checkout=ctx,
               package=package(folder, kind))
    write_new(folder / "build-receipt.json", row)
    return row


def verify(folder, kind, platform, ctx):
    validate_context(ctx)
    raw = (folder / "build-receipt.json").read_bytes()
    row = load(raw)
    require(set(row) == {"schema", "status", "kind", "platform", "checkout", "package"}
            and type(row["schema"]) is int and row["schema"] == 1 and row["status"] == "PACKAGE_BUILT"
            and row["kind"] == kind and row["platform"] == platform, "build receipt schema")
    old = row["checkout"]
    validate_context(old)
    require(all(old[k] == ctx[k] for k in ("repository", "run_id", "revision", "tree"))
            and old["run_attempt"] <= ctx["run_attempt"], "producer checkout/run mismatch")
    require(row["package"] == package(folder, kind), "package bytes mismatch")
    return row, sha(raw)


def consumer(folder, kind, platform, python_version, artifact_id, ctx):
    require(type(artifact_id) is int and artifact_id > 0, "artifact ID")
    require(re.fullmatch(r"3\.[0-9]+", python_version), "consumer Python version")
    row, receipt_sha = verify(folder, kind, platform if kind == "wheel" else "shared", ctx)
    return dict(schema=1, kind=kind, platform=platform, python_version=python_version, artifact_id=artifact_id,
                producer=row["checkout"], consumer=ctx, package=row["package"], build_receipt_sha256=receipt_sha)


def before(folder, kind, platform, python_version, artifact_id, ctx, output):
    row = consumer(folder, kind, platform, python_version, artifact_id, ctx)
    write_new(output, dict(row, status="INSTALL_INPUT_VERIFIED"))
    return row


def finish(folder, kind, platform, python_version, artifact_id, ctx, initial, output):
    row = consumer(folder, kind, platform, python_version, artifact_id, ctx)
    require(load(initial.read_bytes()) == dict(row, status="INSTALL_INPUT_VERIFIED"), "install input changed")
    result = dict(row, status="INSTALLED_SMOKE_PASS")
    write_new(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "before", "finish"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--kind", choices=("wheel", "sdist"), required=True)
    parser.add_argument("--platform", required=True)
    parser.add_argument("--python", default="")
    parser.add_argument("--artifact-id", default="")
    parser.add_argument("--initial", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    ctx = context()
    if args.command == "build":
        build(args.folder, args.kind, args.platform, ctx)
    else:
        require(args.python == f"{sys.version_info.major}.{sys.version_info.minor}", "Python interpreter mismatch")
        common = (args.folder, args.kind, args.platform, args.python, number(args.artifact_id), ctx)
        if args.command == "before":
            before(*common, args.output)
        else:
            finish(*common, args.initial, args.output)


if __name__ == "__main__":
    main()
