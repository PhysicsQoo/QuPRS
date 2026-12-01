"""Acquire immutable CodSpeed release bytes; never cache redirected signed URLs.

No benchmark execution, installer patching, or automatic version update.
An unsuccessful download is infrastructure failure, not a performance result.
"""
from __future__ import annotations

import argparse
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PIN_PATH = Path(__file__).with_name("codspeed-runner-pin.json")
RETRYABLE = {408, 429, 500, 502, 503, 504, 618}
MAX_ATTEMPTS = 3


class InfrastructureFailure(RuntimeError):
    pass


class IntegrityFailure(RuntimeError):
    pass


class HTTPSRedirectOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https":
            raise IntegrityFailure("non-HTTPS redirect refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def identity(path, asset):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != asset["size"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == asset["sha256"]


def recover_cached(target, asset, cache):
    """Never execute or retain invalid cache bytes in the published cache."""
    if identity(target, asset):
        return target
    if not target.exists() and not target.is_symlink():
        return None
    if not target.is_symlink() and not target.is_file():
        raise IntegrityFailure(f"unexpected cache object type: {target.name}")
    # Keep the quarantined object outside the cache and transport upload roots.
    # Rename the symlink itself, never follow it.
    quarantine = Path(tempfile.mkdtemp(prefix="quprs-tool-quarantine-", dir=Path(cache).parent))
    os.replace(target, quarantine / target.name)
    print(f"TOOL_CACHE_CORRUPT_QUARANTINED {target.name}", file=sys.stderr, flush=True)
    return None


def mark_cache_changed():
    marker = os.environ.get("QUPRS_TOOL_CACHE_CHANGED")
    if marker:
        Path(marker).touch()


def acquire(name, cache, *, pin=None, opener=None, sleep=time.sleep, nonce=time.time_ns):
    pin = json.loads(PIN_PATH.read_text()) if pin is None else pin
    if (pin["schema"] == "quprs-codspeed-runner-pin-v1"
            and pin["repository"] == "CodSpeedHQ/codspeed"
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", pin["version"])):
        tag = "v" + pin["version"]
    elif (pin["schema"] == "quprs-codspeed-valgrind-pin-v1"
            and pin["repository"] == "CodSpeedHQ/valgrind-codspeed"
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-0codspeed[0-9]+", pin["version"])):
        tag = pin["version"]
    else:
        raise IntegrityFailure("invalid pinned release")
    if name not in pin["assets"] or Path(name).name != name:
        raise IntegrityFailure("asset not in immutable pin")
    asset = pin["assets"][name]
    if type(asset["size"]) is not int or asset["size"] <= 0 or not re.fullmatch(r"[0-9a-f]{64}", asset["sha256"]):
        raise IntegrityFailure("invalid asset identity")
    root = Path(cache) / pin["version"] / asset["sha256"]
    root.mkdir(parents=True, exist_ok=True)
    target = root / name
    existing = recover_cached(target, asset, cache)
    if existing is not None:
        return existing
    opener = build_opener(HTTPSRedirectOnly()) if opener is None else opener
    canonical = f"https://github.com/{pin['repository']}/releases/download/{tag}/{quote(name)}"
    for attempt in range(MAX_ATTEMPTS):
        # Every retry starts at the canonical release URL with fresh cache key.
        # Do not log signed redirect URL, token, or response body.
        url = f"{canonical}?quprs_request={nonce()}-{attempt}"
        request = Request(url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache",
                                        "User-Agent": "QuPRS-codspeed-bootstrap/1"})
        tmp = None
        try:
            with opener.open(request, timeout=40) as response:
                with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
                    tmp = Path(stream.name)
                    count = 0
                    while chunk := response.read(1024 * 1024):
                        count += len(chunk)
                        if count > asset["size"]:
                            raise IntegrityFailure("asset exceeded pinned size")
                        stream.write(chunk)
                if not identity(tmp, asset):
                    raise IntegrityFailure("downloaded asset digest/size mismatch")
                os.replace(tmp, target)
                tmp = None
                mark_cache_changed()
                return target
        except HTTPError as error:
            if error.code not in RETRYABLE:
                raise InfrastructureFailure(f"non-retryable HTTP {error.code}") from None
            reason = f"HTTP {error.code}"
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
            reason = type(error).__name__
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        if attempt + 1 < MAX_ATTEMPTS:
            sleep(2 * (attempt + 1))
    raise InfrastructureFailure(f"CodSpeed acquisition exhausted {MAX_ATTEMPTS} attempts: {reason}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", required=True)
    parser.add_argument("--cache", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(acquire(args.asset, args.cache))
    except InfrastructureFailure as error:
        parser.exit(1, f"INFRASTRUCTURE_FAILURE: {error}\n")
    except IntegrityFailure as error:
        parser.exit(2, f"INTEGRITY_FAILURE: {error}\n")


if __name__ == "__main__":
    main()
