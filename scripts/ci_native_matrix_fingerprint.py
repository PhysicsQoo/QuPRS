#!/usr/bin/env python3
"""Report-only exact-tree/native test-environment fingerprint.

This witness is not a permission to skip scientific tests. For future reuse
a trusted CI controller must independently verify successful GitHub jobs,
artifact source/identity and the same 16-slot contract.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys


def command(*args: str) -> str:
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=12, check=True
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolved_packages(raw: str) -> list:
    """Canonical installed name/version inventory, without URLs or credentials."""
    try:
        rows = json.loads(raw)
        if not isinstance(rows, list) or not rows:
            return []
        result = []
        for row in rows:
            if not isinstance(row, dict) or set(row) not in ({'name', 'version'}, {'name', 'version', 'editable_project_location'}):
                return []
            name, version = row['name'], row['version']
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name):
                return []
            if not isinstance(version, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.!+_-]*', version):
                return []
            result.append({'name': re.sub(r'[-_.]+', '-', name).lower(), 'version': version})
        if len({r['name'] for r in result}) != len(result):
            return []
        return sorted(result, key=lambda row: row['name'])
    except (ValueError, TypeError):
        return []


def witness() -> dict:
    freeze = command(sys.executable, "-m", "pip", "freeze", "--all")
    packages = "\n".join(sorted(line.strip() for line in freeze.splitlines() if line.strip()))
    resolved = resolved_packages(command(sys.executable, '-m', 'pip', 'list', '--format=json'))
    resolved_sha = digest(json.dumps(resolved, sort_keys=True, separators=(',', ':'), ensure_ascii=True)) if resolved else ''
    submodules = command("git", "submodule", "status", "--recursive")
    contract = Path(".github/workflows/pytest.yml")
    contract_digest = hashlib.sha256(contract.read_bytes()).hexdigest() if contract.is_file() else ""
    image = os.getenv("ImageVersion", "")
    os_image = os.getenv("ImageOS", "")
    rust = command("rustc", "--version", "--verbose")
    native_libs = {
        "gmp": command("pkg-config", "--modversion", "gmp"),
        "mpfr": command("pkg-config", "--modversion", "mpfr"),
    }
    source = {
        "tree": command("git", "rev-parse", "HEAD^{tree}"),
        "submodule_sha256": digest(submodules),  # Empty submodule set is a valid fingerprint.
        "contract_sha256": contract_digest,
        "command_contract": "native-16-python-4-rust-source-v3",
    }
    environment = {
        "image_os": os_image,
        "image_version": image,
        "runner_os": os.getenv("RUNNER_OS", ""),
        "runner_arch": os.getenv("RUNNER_ARCH", ""),
        "python": sys.version.split()[0],
        "rustc_sha256": digest(rust) if rust else "",
        "pip_sha256": digest(packages) if packages else "",
        "resolved_python_packages": resolved,
        "resolved_python_packages_sha256": resolved_sha,
        "native_libs": native_libs,
    }
    critical = [
        source["tree"], source["submodule_sha256"], source["contract_sha256"],
        image, os_image, environment["runner_os"], environment["runner_arch"],
        environment["python"], environment["rustc_sha256"],
        environment["pip_sha256"], resolved_sha, native_libs["gmp"], native_libs["mpfr"],
    ]
    return {
        "schema": 1,
        "slot": f"{os.getenv('MATRIX_PYTHON', '')}|{os.getenv('MATRIX_OS', '')}",
        "job_step_status": os.getenv("TEST_STEP_STATUS", ""),
        "source": source,
        "environment": environment,
        "complete": bool(all(critical)),
        "reuse_decision": "NOT_CERTIFIED",
        "note": "Report-only: never skip a post-merge test from this artifact alone.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    info = witness()
    Path(args.output).write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print("NATIVE_MATRIX_EVIDENCE", info["slot"], info["reuse_decision"], "complete=", info["complete"])


if __name__ == "__main__":
    main()
