"""First-party bootstrap for the unchanged, SHA-pinned upstream CodSpeed CLI.

Cache the upstream archive, not an unverified extracted binary or signed URL.
The official CLI owns instrument setup, actual measurement, OIDC and upload.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile

if __package__:
    from .fetch_codspeed_runner import acquire, identity, PIN_PATH, IntegrityFailure, InfrastructureFailure
else:
    from fetch_codspeed_runner import acquire, identity, PIN_PATH, IntegrityFailure, InfrastructureFailure

MODES = {"simulation", "walltime", "memory"}
ARCHIVES = {
    ("Linux", "x86_64"): "codspeed-runner-x86_64-unknown-linux-musl.tar.gz",
    ("Linux", "aarch64"): "codspeed-runner-aarch64-unknown-linux-musl.tar.gz",
    ("Darwin", "arm64"): "codspeed-runner-aarch64-apple-darwin.tar.gz",
}


def archive_name(system=None, machine=None):
    key = (system or platform.system(), machine or platform.machine())
    if key not in ARCHIVES:
        raise InfrastructureFailure(f"unsupported CodSpeed host: {key}")
    return ARCHIVES[key]


def extract_cli(archive, destination, asset):
    # Verify every cache restore, and extract only one regular executable.
    if not identity(archive, asset):
        raise IntegrityFailure("unverified CodSpeed archive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tarfile.open(archive, "r:gz") as tar:
            candidates = [m for m in tar.getmembers()
                          if PurePosixPath(m.name).name == "codspeed"]
            if len(candidates) != 1:
                raise IntegrityFailure("expected exactly one codspeed archive member")
            member = candidates[0]
            path = PurePosixPath(member.name)
            if (not member.isfile() or path.is_absolute() or ".." in path.parts
                    or not 0 < member.size <= 128 * 1024 * 1024
                    or not member.mode & 0o111):
                raise IntegrityFailure("unsafe CodSpeed executable archive member")
            with tar.extractfile(member) as source, tempfile.NamedTemporaryFile(
                    dir=destination.parent, delete=False) as out:
                tmp = Path(out.name)
                shutil.copyfileobj(source, out)
            if tmp.stat().st_size != member.size:
                raise IntegrityFailure("incomplete extracted executable")
            tmp.chmod(0o755)
            os.replace(tmp, destination)
            tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return destination


def cache_cohort(mode, pin, archive):
    if mode not in MODES:
        raise IntegrityFailure("unsupported mode")
    distro = platform.system()
    if distro == "Linux":
        info = platform.freedesktop_os_release()
        distro = info["ID"] + "-" + info.get("VERSION_ID", "unknown")
    digest = pin["assets"][archive]["sha256"]
    return f"quprs-codspeed-instruments-v1-{mode}-{distro}-{platform.machine()}-{platform.release()}-{digest}"


def run_checked(args, timeout):
    try:
        subprocess.run(args, check=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
        raise InfrastructureFailure(f"CodSpeed preflight failed: {type(e).__name__}") from None


def prepare(mode, cache, bin_dir, instruments, *, pin=None, prefetched=False):
    pin = json.loads(PIN_PATH.read_text()) if pin is None else pin
    if mode not in MODES:
        raise IntegrityFailure("unsupported mode")
    # A failed new preflight must never leave a previous PASS usable.
    bin_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = bin_dir / "preflight.json"
    receipt_path.unlink(missing_ok=True)
    name = archive_name()
    if prefetched:
        archive = cache / pin["version"] / pin["assets"][name]["sha256"] / name
        if not identity(archive, pin["assets"][name]):
            raise IntegrityFailure("missing or invalid this-run CLI archive")
    else:
        archive = acquire(name, cache, pin=pin)
    cli = extract_cli(archive, bin_dir / "codspeed", pin["assets"][name])
    try:
        version = subprocess.check_output([str(cli), "--version"], text=True, timeout=10).strip()
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise InfrastructureFailure("CodSpeed CLI version probe failed") from None
    if not re.search(r"(?:^|\s)" + re.escape(pin["version"]) + r"$", version):
        raise IntegrityFailure("CodSpeed CLI version mismatch")
    # Supported upstream setup API; do not skip setup on the later measured run.
    run_checked([str(cli), "--setup-cache-dir", str(instruments), "setup", "--mode", mode], 300)
    if mode == "simulation":
        try:
            vg = subprocess.check_output(["valgrind", "--version"], text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
            raise InfrastructureFailure("CodSpeed Valgrind unavailable after setup") from None
        if ".codspeed" not in vg:
            raise InfrastructureFailure("not CodSpeed Valgrind after setup")
    with cli.open("rb") as stream:
        executable_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = {
        "schema": "quprs-codspeed-preflight-v1", "version": pin["version"],
        "archive": name, "archive_sha256": pin["assets"][name]["sha256"],
        "executable_sha256": executable_hash, "mode": mode,
        "cohort": cache_cohort(mode, pin, name),
        "status": "PREFLIGHT_PASS",
    }
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=bin_dir,
                                         delete=False) as out:
            tmp = Path(out.name)
            out.write(json.dumps(receipt, sort_keys=True) + "\n")
        os.replace(tmp, receipt_path)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print(json.dumps(receipt, sort_keys=True))
    return receipt


def run_measurement(mode, bin_dir, instruments, command, config, cycle, exclude, track):
    pin = json.loads(PIN_PATH.read_text())
    cli = bin_dir / "codspeed"
    try:
        receipt = json.loads((bin_dir / "preflight.json").read_text())
        if not isinstance(receipt, dict):
            raise ValueError("expected receipt object")
    except (OSError, ValueError):
        raise IntegrityFailure("missing or malformed preflight receipt") from None
    if (receipt.get("schema") != "quprs-codspeed-preflight-v1"
            or receipt.get("archive") != archive_name()
            or receipt.get("archive_sha256") != pin["assets"][archive_name()]["sha256"]
            or receipt.get("status") != "PREFLIGHT_PASS" or receipt.get("mode") != mode
            or receipt.get("version") != pin["version"]
            or receipt.get("cohort") != cache_cohort(mode, pin, archive_name())):
        raise IntegrityFailure("missing or mismatched preflight identity")
    try:
        with cli.open("rb") as stream:
            executable_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        raise IntegrityFailure("preflighted CodSpeed executable missing") from None
    if executable_hash != receipt.get("executable_sha256"):
        raise IntegrityFailure("CodSpeed executable changed after preflight")
    args = [str(cli), "run", f"--mode={mode}", f"--setup-cache-dir={instruments}"]
    for flag, value in (("cycle-estimation", cycle), ("exclude-allocations", exclude)):
        if value:
            if value not in {"true", "false"}:
                raise IntegrityFailure("invalid boolean instrument option")
            args.append(f"--{flag}={value}")
    if track not in {"true", "false", ""}:
        raise IntegrityFailure("invalid subprocess tracking option")
    if track == "true":
        args.append("--simulation-track-subprocess")
    if config:
        args.append(f"--config={config}")
    if command:
        args += ["--", command]
    # Exactly the upstream action's command argument convention and default OIDC.
    output_name = os.environ.get("GITHUB_OUTPUT")
    if not output_name:
        print("EVIDENCE_INCOMPLETE: GITHUB_OUTPUT unavailable")
        return 1
    output = Path(output_name)
    before = output.read_text() if output.exists() else ""
    try:
        result = subprocess.run(args)
    except OSError:
        raise InfrastructureFailure("preflighted CodSpeed CLI could not start") from None
    if result.returncode:
        print("MEASUREMENT_EXECUTION_FAILURE: inspect official CLI log; no performance pass")
        return result.returncode if result.returncode > 0 else 1
    after = output.read_text() if output.exists() else ""
    new_output = after[len(before):] if after.startswith(before) else ""
    run_ids = [line[7:].strip() for line in new_output.splitlines()
               if line.startswith("run-id=")]
    if len(run_ids) != 1 or not run_ids[0]:
        print("EVIDENCE_INCOMPLETE: expected exactly one fresh official CodSpeed run-id")
        return 1
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation", choices=("cohort", "prepare", "run"))
    p.add_argument("--mode", choices=sorted(MODES), required=True)
    p.add_argument("--cache", type=Path)
    p.add_argument("--bin-dir", type=Path)
    p.add_argument("--instruments", type=Path)
    p.add_argument("--command", default="")
    p.add_argument("--config", default="")
    p.add_argument("--cycle", default="")
    p.add_argument("--exclude", default="")
    p.add_argument("--track", default="")
    p.add_argument("--prefetched", action="store_true")
    a = p.parse_args()
    try:
        if a.operation == "cohort":
            print(cache_cohort(a.mode, json.loads(PIN_PATH.read_text()), archive_name()))
        elif a.operation == "prepare":
            prepare(a.mode, a.cache, a.bin_dir, a.instruments, prefetched=a.prefetched)
        else:
            return run_measurement(a.mode, a.bin_dir, a.instruments, a.command,
                                   a.config, a.cycle, a.exclude, a.track)
    except IntegrityFailure as e:
        p.exit(2, f"INTEGRITY_FAILURE: {e}\n")
    except InfrastructureFailure as e:
        p.exit(1, f"INFRASTRUCTURE_FAILURE: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
