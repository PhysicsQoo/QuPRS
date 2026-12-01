#!/usr/bin/env python3
"""Read-only crates.io reconciliation; never publishes or retries a mutation."""
import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def remote(url, missing=False):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "QuPRS release reconciliation"})
            with urllib.request.urlopen(req, timeout=20) as response:
                require(response.status == 200 and response.geturl().startswith("https://"), "unexpected registry response")
                data = response.read(64 * 1024 * 1024 + 1)
                require(len(data) <= 64 * 1024 * 1024, "registry response too large")
                return data
        except urllib.error.HTTPError as error:
            if missing and error.code == 404:
                return None
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)
    raise ValueError("registry unavailable")


def reconcile(version, path, expected, get=remote):
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "stable crate version required")
    require(re.fullmatch(r"[a-f0-9]{64}", expected), "invalid approved crate digest")
    require(path.name == f"quprs-{version}.crate" and path.is_file() and not path.is_symlink(), "crate inventory")
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "local crate differs from approval")
    value = get(f"https://crates.io/api/v1/crates/quprs/{version}", missing=True)
    if value is None:
        return "MISSING"
    row = json.loads(value)["version"]
    require(row["crate"] == "quprs" and row["num"] == version and row["checksum"] == expected
            and row["yanked"] is False, "registry crate identity conflict")
    data = get(f"https://static.crates.io/crates/quprs/quprs-{version}.crate")
    require(data is not None and hashlib.sha256(data).hexdigest() == expected, "registry crate bytes conflict")
    return "PRESENT_EXACT"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "verify"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--crate", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    status = reconcile(args.version, args.crate, args.sha256)
    if args.command == "verify":
        # A successful POST can become visible asynchronously. Reconcile only.
        for delay in (2, 4, 8, 16):
            if status == "PRESENT_EXACT":
                break
            time.sleep(delay)
            status = reconcile(args.version, args.crate, args.sha256)
        require(status == "PRESENT_EXACT", "registry publication not confirmed")
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as stream:
            stream.write("publish_required=" + str(status == "MISSING").lower() + "\n")
    print("CRATE_REGISTRY_" + status)


if __name__ == "__main__":
    main()
