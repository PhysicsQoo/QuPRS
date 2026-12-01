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


def instrument_asset(pin, system=None, machine=None, os_info=None):
    if (system or platform.system()) != "Linux":
        raise InfrastructureFailure("pinned Simulation instrument requires Linux")
    info = platform.freedesktop_os_release() if os_info is None else os_info
    distro = info.get("VERSION_ID")
    if info.get("ID") == "debian" and distro == "12":
        distro = "22.04"
    elif info.get("ID") != "ubuntu":
        raise InfrastructureFailure("unsupported pinned Valgrind distribution")
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(machine or platform.machine())
    instrument = pin["simulation_instrument"]
    name = f"valgrind_{instrument['version']}_ubuntu-{distro}_{arch}.deb"
    if name not in instrument["assets"]:
        raise InfrastructureFailure("unsupported pinned Valgrind target")
    return name, instrument


def prefetch_simulation(cache, pin, *, machine=None):
    """Fetch the complete pinned package set for the consumer architecture.

    ubuntu-latest jobs may use different OS releases in the same run.
    The producer's own distro must not determine the shared bundle.
    """
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(machine or platform.machine())
    if arch is None:
        raise InfrastructureFailure("unsupported shared Instrument architecture")
    instrument = pin["simulation_instrument"]
    names = sorted(name for name in instrument["assets"]
                   if name.endswith(f"_{arch}.deb"))
    if not names:
        raise IntegrityFailure("no pinned Instrument packages for consumer architecture")
    return [acquire(name, cache, pin=instrument) for name in names]


def cached_archive(name, cache, pin):
    asset = pin["assets"][name]
    archive = cache / pin["version"] / asset["sha256"] / name
    if identity(archive, asset):
        return archive
    if archive.exists() or archive.is_symlink():
        raise IntegrityFailure(f"cached official tool digest/size mismatch: {name}")
    return None


def cache_status(mode, cache, pin):
    required = [(archive_name(), pin)]
    if mode == "simulation":
        package, instrument = instrument_asset(pin)
        required.append((package, instrument))
    # Inspect every existing asset, even if another asset is missing.
    results = [cached_archive(name, cache, source) for name, source in required]
    return "hit" if all(result is not None for result in results) else "miss"


def acquire_verified(name, cache, pin, prefetched):
    archive = cached_archive(name, cache, pin)
    if archive is not None:
        print(f"TOOL_CACHE_HIT {name}", flush=True)
        return archive
    # A missing transport artifact is not an integrity violation. Recover
    # from the same immutable upstream pin, never from an unverified mirror.
    print(f"TOOL_CACHE_MISS {name} shared_prefetch={prefetched}", flush=True)
    return acquire(name, cache, pin=pin)


def require_instrument_version(instrument):
    try:
        version = subprocess.check_output(["valgrind", "--version"], text=True, timeout=10).strip()
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise InfrastructureFailure("CodSpeed Valgrind unavailable") from None
    if version != instrument["runtime_version"]:
        raise IntegrityFailure("CodSpeed Valgrind version mismatch")
    return version


def install_simulation_instrument(archive, instrument):
    # Install unchanged official package bytes; no wrapper or patched upstream binary.
    # apt still resolves the OS dependencies and runs package maintainer scripts.
    run_checked(["sudo", "apt-get", "-o", "Acquire::Retries=3", "update"], 180)
    run_checked(["sudo", "apt-get", "-o", "Acquire::Retries=3", "install",
                 "-y", "--allow-downgrades", "--reinstall", str(archive.resolve())], 300)
    require_instrument_version(instrument)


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
    name = archive_name()
    archive = acquire_verified(name, cache, pin, prefetched)
    cli = extract_cli(archive, bin_dir / "codspeed", pin["assets"][name])
    try:
        version = subprocess.check_output([str(cli), "--version"], text=True, timeout=10).strip()
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise InfrastructureFailure("CodSpeed CLI version probe failed") from None
    if not re.search(r"(?:^|\s)" + re.escape(pin["version"]) + r"$", version):
        raise IntegrityFailure("CodSpeed CLI version mismatch")
    instrument_receipt = {}
    if mode == "simulation":
        package, instrument = instrument_asset(pin)
        deb = acquire_verified(package, cache, instrument, prefetched)
        install_simulation_instrument(deb, instrument)
        instrument_receipt = {
            "instrument_package": package,
            "instrument_archive_sha256": instrument["assets"][package]["sha256"],
            "instrument_version": instrument["runtime_version"],
        }
    # The official setup still owns privilege and executor configuration.
    run_checked([str(cli), "--setup-cache-dir", str(instruments), "setup", "--mode", mode], 300)
    if mode == "simulation":
        require_instrument_version(instrument)
    with cli.open("rb") as stream:
        executable_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = {
        "schema": "quprs-codspeed-preflight-v1", "version": pin["version"],
        "archive": name, "archive_sha256": pin["assets"][name]["sha256"],
        "executable_sha256": executable_hash, "mode": mode,
        "cohort": cache_cohort(mode, pin, name),
        "status": "PREFLIGHT_PASS",
        **instrument_receipt,
    }
    receipt_path = bin_dir / "preflight.json"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True) + "\n")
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
    if mode == "simulation":
        package, instrument = instrument_asset(pin)
        if (receipt.get("instrument_package") != package
                or receipt.get("instrument_archive_sha256") != instrument["assets"][package]["sha256"]
                or receipt.get("instrument_version") != instrument["runtime_version"]):
            raise IntegrityFailure("missing or mismatched instrument receipt")
        require_instrument_version(instrument)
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
    p.add_argument("operation", choices=("cohort", "prepare", "run", "prefetch-simulation", "cache-status"))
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
        elif a.operation == "cache-status":
            print(cache_status(a.mode, a.cache, json.loads(PIN_PATH.read_text())))
        elif a.operation == "prefetch-simulation":
            pin = json.loads(PIN_PATH.read_text())
            for package in prefetch_simulation(a.cache, pin):
                print(package)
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
