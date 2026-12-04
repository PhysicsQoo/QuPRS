#!/usr/bin/env python3
"""Admit and replay reviewed documentation archives without a source rebuild."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import zipfile

FILES = {"review.json", "docs.tar.gz", "tag.txt", "source-sha.txt", "base-sha.txt"}
FIELDS = {"schema", "tag", "source_sha", "base_sha", "base_docs_tree",
          "reviewed_docs_tree", "archive_sha256", "run_id", "run_attempt"}
BUILD_JOB = "Check release provenance and stage immutable docs"
WORKFLOW = ".github/workflows/docs-release-publish.yml"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_manifest(folder, tag, source_sha):
    require({p.name for p in folder.iterdir()} == FILES, "Unexpected artifact files")
    require(all(p.is_file() and not p.is_symlink() for p in folder.iterdir()),
            "Artifact must contain regular files")
    m = json.loads((folder / "review.json").read_text())
    require(set(m) == FIELDS and m["schema"] == 1, "Invalid manifest schema")
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) and m["tag"] == tag,
            "Tag mismatch")
    require(m["source_sha"] == source_sha, "Release source mismatch")
    for key in ("source_sha", "base_sha", "base_docs_tree", "reviewed_docs_tree"):
        require(isinstance(m[key], str) and re.fullmatch(r"[0-9a-f]{40}", m[key]),
                "Invalid Git identity: " + key)
    for key in ("run_id", "run_attempt"):
        require(type(m[key]) is int and m[key] > 0, "Invalid run identity")
    require(digest(folder / "docs.tar.gz") == m["archive_sha256"], "Archive digest mismatch")
    for name, key in (("tag.txt", "tag"), ("source-sha.txt", "source_sha"), ("base-sha.txt", "base_sha")):
        require((folder / name).read_text().strip() == m[key], "Artifact marker mismatch")
    return m


def unpack_docs(folder, destination):
    destination.mkdir(parents=True, exist_ok=False)
    seen = set()
    with tarfile.open(folder / "docs.tar.gz", "r:gz") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            require(path.parts and path.parts[0] == "docs" and
                    not path.is_absolute() and
                    all(p not in {".", "..", ".git"} for p in path.parts),
                    "Archive path outside docs")
            require(path not in seen, "Duplicate archive path")
            seen.add(path)
            require(member.isdir() or member.isfile(), "Non-regular archive entry")
            archive.extract(member, destination, filter="data")
    require((destination / "docs").is_dir(), "Missing docs tree")


def validate_origin(meta, run, jobs, manifest, artifact_id):
    expected_name = f'reviewed-stable-docs-{manifest["tag"]}-{manifest["source_sha"]}'
    require(meta.get("id") == artifact_id and meta.get("name") == expected_name
            and meta.get("expired") is False, "Artifact identity mismatch")
    require(meta.get("workflow_run", {}).get("id") == manifest["run_id"] == run.get("id"),
            "Artifact run mismatch")
    historical = (run.get("path") == WORKFLOW and run.get("head_branch") == "main"
                  and run.get("event") in {"workflow_run", "workflow_dispatch"})
    signed_tag = (run.get("path") == ".github/workflows/python-publish.yml"
                  and run.get("event") == "push" and run.get("head_branch") == manifest["tag"]
                  and run.get("head_sha") == manifest["source_sha"])
    require((historical or signed_tag) and run.get("status") == "completed", "Untrusted original workflow")
    expected_job = "Publish and verify stable documentation and Browser / " + BUILD_JOB if signed_tag else BUILD_JOB
    require(any(job.get("name") == expected_job and job.get("conclusion") == "success"
                and job.get("run_id") == manifest["run_id"]
                and job.get("run_attempt") == manifest["run_attempt"]
                for job in jobs), "Original review job did not succeed")


def replay(args):
    repository = os.environ["GITHUB_REPOSITORY"]
    def gh(endpoint):
        return subprocess.check_output(["gh", "api", f"repos/{repository}/{endpoint}"])
    meta = json.loads(gh(f"actions/artifacts/{args.artifact_id}"))
    require(meta.get("id") == args.artifact_id and meta.get("expired") is False,
            "Unavailable artifact")
    expected = meta.get("digest", "")
    require(isinstance(expected, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", expected),
            "Missing registry archive digest")
    zip_path = args.folder.parent / "reviewed-original.zip"
    with zip_path.open("xb") as stream:
        subprocess.run(["gh", "api", f"repos/{repository}/actions/artifacts/{args.artifact_id}/zip"],
                       stdout=stream, check=True)
    require("sha256:" + digest(zip_path) == expected, "Artifact ZIP digest mismatch")
    args.folder.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        require(len(names) == len(FILES) and set(names) == FILES, "Unexpected ZIP members")
        for name in names:
            with archive.open(name) as source, (args.folder / name).open("xb") as dest:
                shutil.copyfileobj(source, dest)
    m = validate_manifest(args.folder, args.tag, args.source_sha)
    run = json.loads(gh(f'actions/runs/{m["run_id"]}'))
    jobs = json.loads(gh(f'actions/runs/{m["run_id"]}/attempts/{m["run_attempt"]}/jobs?per_page=100'))
    validate_origin(meta, run, jobs["jobs"], m, args.artifact_id)
    require(run.get("repository", {}).get("full_name") == repository, "Wrong repository")
    head = run.get("head_sha", "")
    require(re.fullmatch(r"[0-9a-f]{40}", head), "Invalid original policy revision")
    subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], check=True)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        for key in ("base_sha", "base_docs_tree", "reviewed_docs_tree", "archive_sha256"):
            print(f"{key}={m[key]}", file=out)
    print(f'REVIEWED_DOCS_REPLAY_ADMITTED artifact={args.artifact_id} run={m["run_id"]} digest={expected}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("replay", "unpack"):
        p = sub.add_parser(mode)
        p.add_argument("folder", type=Path)
        p.add_argument("--tag", required=True)
        p.add_argument("--source-sha", required=True)
        if mode == "replay":
            p.add_argument("--artifact-id", required=True, type=int)
        else:
            p.add_argument("--destination", required=True, type=Path)
            p.add_argument("--base-tree", required=True)
            p.add_argument("--reviewed-tree", required=True)
    args = parser.parse_args()
    if args.mode == "replay":
        replay(args)
    else:
        m = validate_manifest(args.folder, args.tag, args.source_sha)
        require(m["base_docs_tree"] == args.base_tree and
                m["reviewed_docs_tree"] == args.reviewed_tree, "Reviewed tree mismatch")
        unpack_docs(args.folder, args.destination)


if __name__ == "__main__":
    main()
