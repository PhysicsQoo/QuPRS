"""Exact published GPMC source identity for benchmark/CI provenance."""
from pathlib import Path
import re

from scripts.install_gpmc_release import SOURCE_COMMIT

MANIFEST = Path(__file__).resolve().parents[1] / "src/QuPRS/utils/gpmc-release.txt"


def source_commit() -> str:
    markers = [line[2:] for line in MANIFEST.read_text(encoding="ascii").splitlines()
               if line.startswith("# ") and re.fullmatch(r"[a-f0-9]{40}", line[2:])]
    if len(markers) != 1:
        raise ValueError("Missing or ambiguous pinned GPMC release source SHA")
    if markers[0] != SOURCE_COMMIT:
        raise ValueError("GPMC release source SHA mismatch between pin manifest and installer")
    return markers[0]
