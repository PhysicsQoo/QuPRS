"""Immutable shared CodSpeed transport identity (not a measurement receipt)."""
import argparse
import os
import re

CLI = "quprs-codspeed-cli-linux-x64"
GANAK = "quprs-ganak-2-8-0-linux-x64"


def positive(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError("invalid GitHub run identity")
    return int(value)


def names(run_id, attempt):
    positive(run_id)
    positive(attempt)
    suffix = f"-run-{run_id}-attempt-{attempt}"
    return CLI + suffix, GANAK + suffix


def verify(cli, ganak, run_id, current_attempt):
    positive(run_id)
    maximum = positive(current_attempt)
    match = re.fullmatch(re.escape(CLI) + r"-run-" + re.escape(run_id)
                         + r"-attempt-([1-9][0-9]*)", cli)
    if not match:
        raise ValueError("missing or foreign CLI prefetch identity")
    attempt = match.group(1)
    if positive(attempt) > maximum or (cli, ganak) != names(run_id, attempt):
        raise ValueError("inconsistent or future prefetch identity")
    return attempt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("names", "verify"))
    parser.add_argument("--cli", default="")
    parser.add_argument("--ganak", default="")
    args = parser.parse_args()
    run_id = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    if args.operation == "names":
        cli, ganak = names(run_id, attempt)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"cli={cli}\nganak={ganak}\n")
    else:
        print("PREFETCH_IDENTITY_PASS attempt=" + verify(
            args.cli, args.ganak, run_id, attempt))


if __name__ == "__main__":
    main()
