"""Download selected immutable GitHub artifact IDs, verify archive bytes, isolate logical evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile


def extract_verified(archive, destination, digest):
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("artifact ZIP digest mismatch")
    with zipfile.ZipFile(archive) as z:
        seen = set()
        for member in z.infolist():
            path = PurePosixPath(member.filename)
            mode = (member.external_attr >> 16) & 0o170000
            if (not path.parts or path.is_absolute() or ".." in path.parts
                    or "\\" in member.filename or path in seen
                    or mode not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError("unsafe or duplicate ZIP member")
            seen.add(path)
        destination.mkdir(parents=True, exist_ok=False)
        for member in z.infolist():
            target = destination.joinpath(*PurePosixPath(member.filename).parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(member) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--selection", type=Path, required=True)
    p.add_argument("--destination", type=Path, required=True)
    p.add_argument("--sha", required=True)
    a = p.parse_args()
    selection = json.loads(a.selection.read_text())
    if (selection["schema"] != "quprs-codspeed-attempt-selection-v1"
            or selection["sha"] != a.sha
            or selection["run_id"] != int(os.environ["GITHUB_RUN_ID"])
            or selection["aggregation_attempt"] != int(os.environ["GITHUB_RUN_ATTEMPT"])):
        raise ValueError("selection identity mismatch")
    repository = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("invalid repository")
    a.destination.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        for row in selection["selected"]:
            logical, artifact_id = row["logical"], row["id"]
            if (not re.fullmatch(r"[a-z0-9-]+", logical)
                    or type(artifact_id) is not int or artifact_id <= 0
                    or not re.fullmatch(r"sha256:[0-9a-f]{64}", row["digest"])):
                raise ValueError("invalid selection row")
            archive = Path(tmp) / "artifact.zip"
            with archive.open("wb") as output:
                subprocess.run(["gh", "api", "--method", "GET",
                                f"repos/{repository}/actions/artifacts/{artifact_id}/zip"],
                               stdout=output, check=True, timeout=120)
            destination = "walltime-report" if logical == "paired-codspeed-walltime-provenance" else logical
            extract_verified(archive, a.destination / destination, row["digest"])
    print("CODSPEED_ATTEMPT_ARCHIVES_VERIFIED", len(selection["selected"]))


if __name__ == "__main__":
    main()
