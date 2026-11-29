"""W2 official provider preflight; does not assert circuit or browser parity."""
import json
import subprocess
import sys
from pathlib import Path

REPO = "PhysicsQoo/RaWMoCS"
PIN = {
    "version": "0.5.0",
    "revision": "9e2d81587a5a07719512d2b1db1881acecdd86b9",
    "release_id": 461581881,
    "distribution_zip_sha256": "133c2e25aad450b27d4dfd06f2643cc01c7c404c3889f1bf0549b94df2783be5",
    "provenance_sha256": "16df9f5b7f1ef533b76a2d9d92b7f135dcec39f30d7f407c226643b1c2867d5c",
}
ASSETS = {
    "rawmocs-0.5.0-wasm.zip": (804683329, PIN["distribution_zip_sha256"]),
    "wasm-provenance.json": (804683328, PIN["provenance_sha256"]),
    "rawmocs-0.5.0-wasm-source.zip": (804683326, "f1bd35632929eb308feb1a5f6fbdf28cd24d91f2d525ce0b0850d813e9995a5b"),
    "wasm-review.json": (804683330, "8c282364452cb8520bdb24fd6503a7e6a5f8b95f782753e3d97cf72c2033aa37"),
}
CRATE_SHA = "e8140609b54a1e968fba156407459b577bbe1337aa3a8ae2cd7f0fbfb95d38ea"


def main():
    provider, work = (Path(p).resolve() for p in sys.argv[1:])
    evidence = work / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    receipt = {"status": "HOLD", "pin": PIN, "scope": "official-provider-only"}
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=provider, text=True).strip()
        if revision != PIN["revision"]:
            raise RuntimeError("provider verifier revision mismatch")
        # Reuse upstream exact-release verification, not its build or standalone UI.
        sys.path.insert(0, str(provider / "scripts" / "playground"))
        from assemble import verify_metadata, verify_payload
        from release_source import api, digest, require, tag_commit

        release = api(f"repos/{REPO}/releases/{PIN['release_id']}")
        tag = "v" + PIN["version"]
        assets = verify_metadata(PIN, release, tag_commit(tag))
        rows = {a["name"]: a for a in release["assets"]}
        for name, (asset_id, expected) in ASSETS.items():
            require(rows[name]["id"] == asset_id and assets[name] == "sha256:" + expected,
                    f"asset identity: {name}")
        require(assets["rawmocs-0.5.0.crate"] == "sha256:" + CRATE_SHA, "crate digest")
        downloads = work / "downloads"
        downloads.mkdir()
        cmd = ["gh", "release", "download", tag, "-R", REPO, "--dir", str(downloads)]
        for name in ASSETS:
            cmd += ["--pattern", name]
        subprocess.run(cmd, check=True, timeout=180)
        for name, (_, expected) in ASSETS.items():
            require(digest((downloads / name).read_bytes()) == expected, f"asset bytes: {name}")
        manifest, binary = verify_payload(
            PIN, assets, (downloads / "wasm-provenance.json").read_bytes(),
            (downloads / "rawmocs-0.5.0-wasm.zip").read_bytes(),
        )
        stage = work / "official"
        stage.mkdir()
        for name, data in binary.items():
            out = stage / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        (stage / "PROVENANCE.json").write_text(json.dumps(manifest, indent=2) + "\n")
        receipt.update(status="W2_OFFICIAL_PROVIDER_STAGE_PASS", manifest=manifest,
                       asset_ids={name: row[0] for name, row in ASSETS.items()},
                       circuit_parity="NOT_RUN", browser_parity="NOT_RUN")
        print(receipt["status"], flush=True)
    finally:
        (evidence / "official-provider.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
