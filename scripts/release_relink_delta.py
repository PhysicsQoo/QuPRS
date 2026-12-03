#!/usr/bin/env python3
"""Replay an explicitly approved historical external relink witness.

The historical witness is never rewritten. This is a narrow recipient-evidence
delta check, not a new relink runtime test or a general license determination.
"""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import urllib.request
import zipfile

from release_delivery import check_receipt, entries, require, sha

PROOF = "external-relink-delta.json"
WITNESS = "external-modified-mpfr-witness.json"
ROUTE_FILES = (WITNESS, "external-relink-route.json", "source-relink-index.json")
RECIPE = "prepare_external_relink_sources.py"
PLATFORMS = {"linux-x64", "linux-arm64", "macos-intel", "macos-arm64"}
FIRST_PARTY_NATIVE = "QuPRS/_pathsum_rust.abi3.so"
REPLACED_SOURCE = {
    "BUILD-INPUTS.md", "provenance/rust-receipt.json",
    "provenance/versioned-binding.json", "rust/quprs-native-rust-source-candidate.tar.gz",
}


def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def source_inventory(path, expected, tree):
    """Verify all tar members in a single sequential pass, without extracting."""
    require(digest(expected) and file_sha(path) == expected, "source archive digest")
    actual = {}
    raw = None
    with tarfile.open(path, "r|gz") as t:
        for member in t:
            n = member.name
            p = PurePosixPath(n)
            require(member.isfile() and p.parts and p.as_posix() == n
                    and not p.is_absolute() and ".." not in p.parts
                    and ".git" not in p.parts and not any(c in n for c in "\\\r\n\0"),
                    "unsafe source member " + n)
            require(n not in actual and not (n == "source-only-manifest.json" and raw is not None),
                    "duplicate source member " + n)
            stream = t.extractfile(member)
            if n == "source-only-manifest.json":
                require(member.size <= 8 * 1024**2, "source manifest too large")
                raw = stream.read()
            else:
                actual[n] = hashlib.file_digest(stream, "sha256").hexdigest()
    require(raw is not None, "source manifest missing")
    manifest = json.loads(raw)
    require(manifest["tree"] == tree and manifest["distribution_authorized"] is False
            and manifest["status"] == "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY"
            and actual == manifest["sources"], "source manifest or member inventory")
    return manifest, raw


def version_key(version):
    require(isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version),
            "stable version required")
    return tuple(map(int, version.split(".")))


def source_delta(old, old_raw, new, old_version, new_version, old_source):
    """Require exact retention of every historical member except four replaced
    first-party/aggregate files. Reject unexpected new external source members.
    """
    a, b = old["sources"], new["sources"]
    require(REPLACED_SOURCE <= set(a) and REPLACED_SOURCE <= set(b), "source replacement inventory")
    retained = {n: h for n, h in a.items() if n not in REPLACED_SOURCE}
    require(retained and all(b.get(n) == h for n, h in retained.items()), "historical source or recipe drift")
    previous_manifest = "provenance/v" + old_version.replace(".", "") + "-source-only-manifest.json"
    new_prefix = "provenance/v" + new_version.replace(".", "")
    allowed = {previous_manifest, new_prefix + "-crate-admission.json", new_prefix + "-relink-witness.json"}
    added = set(b) - set(a)
    require(allowed <= added and all(n in allowed or
            re.fullmatch(r"toolchain/rust-\d+\.\d+\.\d+/COPYRIGHT(?:-library)?\.html", n)
            for n in added), "unreviewed new source member")
    require(b[previous_manifest] == sha(old_raw) and new["historical_source_only_sha256"] == old_source
            and new["historical_source_tree"] == old["tree"], "historical source binding")
    return retained


def native_members(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = entries(z)
    return {n: sha(b) for n, b in members.items() if b[:4] == b"\x7fELF" or
            b[:4].hex() in {"feedface", "feedfacf", "cefaedfe", "cffaedfe",
                            "cafebabe", "bebafeca", "cafebabf", "bfbafeca"}}


def external_members(members):
    require(FIRST_PARTY_NATIVE in members and len(members) == 6
            and all(digest(h) for h in members.values()), "native member inventory")
    return {n: h for n, h in members.items() if n != FIRST_PARTY_NATIVE}


def wheel_delta(old_delivery, current_request, dist):
    old = {v["platform"]: v for v in old_delivery["wheels"].values()}
    current = {v["platform"]: (n, v) for n, v in current_request["wheels"].items()}
    require(len(old_delivery["wheels"]) == len(current_request["wheels"]) == 4
            and set(old) == set(current) == PLATFORMS, "four-platform wheel inventory")
    result = {}
    for platform in sorted(PLATFORMS):
        name, row = current[platform]
        require(Path(name).name == name and name.endswith(".whl"), "wheel filename")
        data = (dist / name).read_bytes()
        require(sha(data) == row["sha256"], "current admitted wheel digest")
        a = external_members(old[platform]["native_members"])
        b = external_members(native_members(data))
        require(a == b, "external native member drift " + platform)
        result[platform] = b
    return result


def check_witness(raw, tree, source, members):
    w = json.loads(raw)
    require(w["tree"] == tree and w["source_sha256"] == source
            and w["status"] == "EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS"
            and w["distribution_authorized"] is False
            and w["official_wheel_modified"] is False
            and w["rebuilt_executables_distributed"] is False
            and isinstance(w["scope"], str) and w["scope"].strip(), "historical relink witness")
    require(set(w["solver_observations"]) == {"ganak", "gpmc"}, "historical solver scope")
    for name, row in w["solver_observations"].items():
        require(row["marker"] is True and isinstance(row["original_count"], list)
                and row["original_count"] and row["original_count"] == row["modified_count"]
                and row["original_sha256"] == members["linux-x64"]["QuPRS/utils/wmc_tools/" + name],
                "historical relink observation " + name)
    return w


def retarget_recipe(before, old_request, new_request, old_count, new_count):
    replacements = (
        (old_request["source_archive"]["sha256"].encode(), new_request["source_archive"]["sha256"].encode()),
        (old_request["engineering_tree"].encode(), new_request["engineering_tree"].encode()),
        (('len(m["sources"])==' + str(old_count)).encode(),
         ('len(m["sources"])==' + str(new_count)).encode()),
    )
    for a, b in replacements:
        require(before.count(a) == 1 and a != b, "unexpected historical reconstruction recipe")
        before = before.replace(a, b)
    return before


def recipe_delta(old_guide, new_guide, old_request, new_request, old_count, new_count):
    for n in ROUTE_FILES:
        require(new_guide[n] == old_guide[n], "historical route or witness changed: " + n)
    before = retarget_recipe(old_guide[RECIPE], old_request, new_request, old_count, new_count)
    require(new_guide[RECIPE] == before, "recipient reconstruction recipe drift")
    return sha(before)


def public_asset(release, tag, name, expected, root):
    """Read exact prior public bytes. Never trust a candidate-supplied URL."""
    require(Path(name).name == name and digest(expected), "historical asset pin")
    rows = [x for x in release["assets"] if x["name"] == name]
    require(len(rows) == 1 and rows[0]["digest"] == "sha256:" + expected, "historical asset metadata " + name)
    url = "https://github.com/PhysicsQoo/QuPRS/releases/download/" + tag + "/" + name
    path = root / name
    request = urllib.request.Request(url, headers={"User-Agent": "QuPRS historical evidence admission"})
    with urllib.request.urlopen(request, timeout=60) as response, path.open("wb") as f:
        require(response.status == 200 and response.geturl().startswith("https://"), "historical asset inaccessible")
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            require(total <= 1024**3, "historical asset exceeds bound")
            f.write(chunk)
    require(file_sha(path) == expected, "historical public asset digest " + name)
    return path


def load_history(tag, commit, tag_object, root, *, publishing=False, include_source=True):
    """Use trusted GitHub API and commit-addressed approval, then public assets.
    The explicit historical identity must be pinned in the current review proof.
    """
    from prepare_admitted_release import api, run
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag) and re.fullmatch(r"[0-9a-f]{40}", commit)
            and re.fullmatch(r"[0-9a-f]{40}", tag_object), "historical tag pin")
    ref = api("git/ref/tags/" + tag)
    obj = api("git/tags/" + tag_object)
    require(ref["ref"] == "refs/tags/" + tag and ref["object"]["type"] == "tag"
            and ref["object"]["sha"] == obj["sha"] == tag_object
            and obj["tag"] == tag and obj["object"]["type"] == "commit"
            and obj["object"]["sha"] == commit and obj["verification"]["verified"] is True
            and obj["verification"]["reason"] == "valid", "historical signed tag")
    ancestry = api("compare/" + commit + "...main")
    require(ancestry["status"] in {"identical", "ahead"} and ancestry["behind_by"] == 0,
            "historical tag outside main ancestry")
    if publishing:
        subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], check=True)
    approval_raw = run("git", "show", commit + ":releases/stable-request.json")
    a = json.loads(approval_raw)
    require("v" + a["version"] == tag and a["distribution_authorized"] is True
            and a["publication_authorized"] is True
            and all(a[k] == "PASS" for k in ("license_review", "corresponding_source_review", "relink_review"))
            and isinstance(a["review_reference"], str) and a["review_reference"].strip(),
            "historical approval not valid")
    release = api("releases/tags/" + tag)
    require(release["tag_name"] == tag and release["draft"] is False and release["prerelease"] is False,
            "historical release status")
    request_raw = public_asset(release, tag, "release-request.json", a["request"]["sha256"], root).read_bytes()
    r = json.loads(request_raw)
    delivery_raw = public_asset(release, tag, "final-delivery-candidate.json", a["delivery"]["sha256"], root).read_bytes()
    d = check_receipt(a, r, delivery_raw)
    require(r["status"] == "RELEASE_REQUEST_CANDIDATE_ONLY" and r["version"] == a["version"]
            and r["distribution_authorized"] is False and r["publication_authorized"] is False,
            "historical request status")
    for name, row in d["wheels"].items():
        rows = [x for x in release["assets"] if x["name"] == name]
        require(len(rows) == 1 and rows[0]["digest"] == "sha256:" + row["sha256"],
                "historical released wheel binding")
    guide = public_asset(release, tag, "quprs-" + tag + "-source-delivery.zip",
                         a["delivery"]["guide_sha256"], root).read_bytes()
    source = public_asset(release, tag, r["source_archive"]["name"], r["source_archive"]["sha256"], root) if include_source else None
    return {"tag": tag, "commit": commit, "tag_object": tag_object, "approval_raw": approval_raw,
            "request_raw": request_raw, "delivery_raw": delivery_raw, "guide": guide, "source": source}


def historical_witness(history, approval, old_request, old, old_guide, om, omraw, members):
    """Keep the actual witness identity; replay one already approved delta.

    Only one intermediate hop is supported. The signed predecessor approval
    pins its exact delta; all root/previous source and recipe bytes are checked.
    No runtime witness is synthesized and no current approval is granted.
    """
    witness = old_guide[WITNESS]
    if PROOF not in old_guide:
        require("external_relink_delta_sha256" not in approval["delivery"]
                and "external_relink_delta_sha256" not in old["delivery"], "missing historical delta")
        return check_witness(witness, old_request["engineering_tree"],
                             old_request["source_archive"]["sha256"], members), {}
    raw, p = check_delta_pin(approval, old, old_guide)
    require(version_key(p["historical_tag"].removeprefix("v")) < version_key(approval["version"]),
            "historical delta order")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="quprs-relink-root-") as tmp:
        root = load_history(p["historical_tag"], p["historical_commit"], p["historical_tag_object"], Path(tmp))
        ra = json.loads(root["approval_raw"]); rr = json.loads(root["request_raw"])
        rd = check_receipt(ra, rr, root["delivery_raw"])
        with zipfile.ZipFile(io.BytesIO(root["guide"])) as z:
            rg = entries(z)
        require(PROOF not in rg and "external_relink_delta_sha256" not in ra["delivery"]
                and "external_relink_delta_sha256" not in rd["delivery"], "historical chain exceeds bounded scope")
        require(witness == rg[WITNESS] and sha(witness) == rd["delivery"]["external_relink_witness_sha256"],
                "original witness bytes changed")
        rm, rmraw = source_inventory(root["source"], rr["source_archive"]["sha256"], rr["engineering_tree"])
        retained = source_delta(rm, rmraw, om, ra["version"], approval["version"], rr["source_archive"]["sha256"])
        root_members = {v["platform"]: external_members(v["native_members"]) for v in rd["wheels"].values()}
        prev_members = {v["platform"]: external_members(v["native_members"]) for v in old["wheels"].values()}
        require(set(root_members) == set(prev_members) == PLATFORMS and root_members == prev_members == members,
                "historical external member chain")
        require(om["external_exact_identity"] == sum(map(len, members.values()))
                and om["staged_wheels"] == {v["platform"]: v["sha256"] for v in old_request["wheels"].values()},
                "historical intermediate wheel binding")
        w = check_witness(witness, rr["engineering_tree"], rr["source_archive"]["sha256"], members)
        recipe = recipe_delta(rg, old_guide, rr, old_request, len(rm["sources"]), len(om["sources"]))
        expected = {
            "schema": 1, "status": "EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY",
            "historical_tag": root["tag"], "historical_commit": root["commit"],
            "historical_tag_object": root["tag_object"], "historical_approval_sha256": sha(root["approval_raw"]),
            "historical_request_sha256": sha(root["request_raw"]), "historical_delivery_sha256": sha(root["delivery_raw"]),
            "historical_guide_sha256": sha(root["guide"]), "historical_tree": rr["engineering_tree"],
            "historical_source_sha256": rr["source_archive"]["sha256"], "historical_witness_sha256": sha(witness),
            "historical_scope": w["scope"], "current_tree": old_request["engineering_tree"],
            "current_source_sha256": old_request["source_archive"]["sha256"], "external_native_members": members,
            "retained_source_members": retained, "recipient_reconstruction_sha256": recipe,
            "historical_route_files": {n: sha(rg[n]) for n in ROUTE_FILES},
            "distribution_authorized": False, "publication_authorized": False,
        }
        require(raw == encode(expected), "signed intermediate delta replay mismatch")
        origin = {"witness_origin_tag": root["tag"], "witness_origin_commit": root["commit"],
                  "witness_origin_tag_object": root["tag_object"], "witness_origin_tree": rr["engineering_tree"],
                  "witness_origin_source_sha256": rr["source_archive"]["sha256"],
                  "intermediate_delta_sha256": sha(raw)}
        return w, origin


def derive_delta(history, r, guide, source, dist):
    """Recompute exact proof from trusted history and current admitted bytes."""
    a = json.loads(history["approval_raw"])
    old_request = json.loads(history["request_raw"])
    old = check_receipt(a, old_request, history["delivery_raw"])
    require(version_key(a["version"]) < version_key(r["version"]) and history["tag"] == "v" + a["version"],
            "historical version order")
    require(sha(history["request_raw"]) == a["request"]["sha256"]
            and sha(history["guide"]) == a["delivery"]["guide_sha256"], "historical input binding")
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        old_guide = entries(z)
    old_source = old_request["source_archive"]["sha256"]
    old_tree = old_request["engineering_tree"]
    current_source = r["source_archive"]["sha256"]
    om, omraw = source_inventory(history["source"], old_source, old_tree)
    nm, _ = source_inventory(source, current_source, r["engineering_tree"])
    retained = source_delta(om, omraw, nm, a["version"], r["version"], old_source)
    members = wheel_delta(old, r, dist)
    require(nm["external_exact_identity"] == sum(map(len, members.values()))
            and nm["staged_wheels"] == {v["platform"]: v["sha256"] for v in r["wheels"].values()},
            "current source wheel binding")
    witness = old_guide[WITNESS]
    require(sha(witness) == old["delivery"]["external_relink_witness_sha256"], "historical witness digest")
    w, origin = historical_witness(history, a, old_request, old, old_guide, om, omraw, members)
    recipe = recipe_delta(old_guide, guide, old_request, r, len(om["sources"]), len(nm["sources"]))
    return {
        "schema": 1, "status": "EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY",
        "historical_tag": history["tag"], "historical_commit": history["commit"],
        "historical_tag_object": history["tag_object"],
        "historical_approval_sha256": sha(history["approval_raw"]),
        "historical_request_sha256": sha(history["request_raw"]),
        "historical_delivery_sha256": sha(history["delivery_raw"]),
        "historical_guide_sha256": sha(history["guide"]),
        "historical_tree": old_tree, "historical_source_sha256": old_source,
        "historical_witness_sha256": sha(witness), "historical_scope": w["scope"],
        "current_tree": r["engineering_tree"], "current_source_sha256": current_source,
        "external_native_members": members, "retained_source_members": retained,
        "recipient_reconstruction_sha256": recipe,
        "historical_route_files": {n: sha(old_guide[n]) for n in ROUTE_FILES},
        **origin,
        "distribution_authorized": False, "publication_authorized": False,
    }


def check_delta_pin(a, d, guide, *, review_only=False):
    if review_only:
        require(a["distribution_authorized"] is False and a["publication_authorized"] is False,
                "candidate replay cannot authorize")
    else:
        require(a["distribution_authorized"] is True and a["publication_authorized"] is True
                and a["relink_review"] == "PASS", "explicit current relink approval required")
    raw = guide[PROOF]
    expected = a["delivery"]["external_relink_delta_sha256"]
    require(digest(expected) and sha(raw) == expected == d["delivery"]["external_relink_delta_sha256"],
            "reviewed external relink delta digest")
    p = json.loads(raw)
    require(p["status"] == "EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY"
            and p["distribution_authorized"] is False and p["publication_authorized"] is False,
            "delta proof cannot authorize")
    return raw, p


def verify_delta(a, r, d, guide, source, dist, *, review_only=False):
    import tempfile
    raw, p = check_delta_pin(a, d, guide, review_only=review_only)
    with tempfile.TemporaryDirectory() as tmp:
        history = load_history(p["historical_tag"], p["historical_commit"], p["historical_tag_object"],
                               Path(tmp), publishing=True)
        expected = derive_delta(history, r, guide, source, dist)
    require(raw == encode(expected), "external relink delta recomputation mismatch")
    require(d["delivery"]["external_relink_witness_sha256"] == expected["historical_witness_sha256"],
            "delivery historical witness binding")
    print("HISTORICAL_EXTERNAL_RELINK_DELTA_REPLAY_PASS", len(expected["external_native_members"]),
          len(expected["retained_source_members"]), flush=True)


def bind_external_wheels(history, version, tree, revision, packages, native, anchor_dist, out):
    """Bind unchanged external notices and the actual wheel-build Rust toolchain."""
    import csv
    from release_delivery import verify_record
    from seal_native_wheel_notices import record_hash, write_member

    a = json.loads(history["approval_raw"])
    old_request = json.loads(history["request_raw"])
    old = check_receipt(a, old_request, history["delivery_raw"])
    require(version_key(a["version"]) < version_key(version), "historical version order")
    old_sha = old_request["source_archive"]["sha256"]
    om, _ = source_inventory(history["source"], old_sha, old_request["engineering_tree"])
    nr = json.loads((native / "source-candidate.json").read_bytes())
    require(nr["status"] == "RUST_SOURCE_CANDIDATE_ONLY" and nr["tree"] == tree
            and nr["distribution_authorized"] is False and nr["publication_authorized"] is False,
            "current native source identity")
    require(re.fullmatch(r"[0-9a-f]{40}", revision) and re.fullmatch(r"[0-9a-f]{40}", nr["revision"]),
            "source revision identity")
    name = nr["archive"]["name"]
    require(Path(name).name == name and name.endswith(".tar.gz"), "native source name")
    rust_sha = file_sha(native / name)
    require(rust_sha == nr["archive"]["sha256"], "native source digest")
    sdist_name = nr["sdist"]["name"]
    require(sdist_name == "quprs-" + version + ".tar.gz"
            and file_sha(packages / "all-builds-dist-sdist" / sdist_name) == nr["sdist"]["sha256"],
            "current sdist digest")
    runners = {"linux-x64": "ubuntu-latest", "linux-arm64": "ubuntu-24.04-arm",
               "macos-intel": "macos-15-intel", "macos-arm64": "macos-15"}
    historical = {row["platform"]: row for row in old["wheels"].values()}
    require(len(old["wheels"]) == len(historical) == 4 and set(historical) == PLATFORMS,
            "anchor wheel inventory")
    toolchains = {}
    rows = []
    out.mkdir()
    with tarfile.open(history["source"], "r:gz") as ht:
        for platform, runner in sorted(runners.items()):
            candidates = list((packages / ("all-builds-dist-wheels-" + runner)).glob("*.whl"))
            require(len(candidates) == 1, "single candidate wheel " + platform)
            wheel = candidates[0]
            original = wheel.read_bytes()
            native_hashes = native_members(original)
            external = external_members(native_hashes)
            lr = json.loads((packages / ("quprs-wheel-linkage-" + runner) / "registry-notice-receipt.json").read_bytes())
            require(lr["status"] == "REGISTRY_NOTICE_REPACK_PASS" and lr["tree"] == tree
                    and lr["wheel"] == wheel.name and lr["sha256"] == sha(original)
                    and lr["source_archive_sha256"] == rust_sha and lr["native_members"] == native_hashes
                    and lr["distribution_authorized"] is False, "current wheel linkage " + platform)
            prior = historical[platform]
            require(Path(prior["filename"]).name == prior["filename"] and prior["filename"].endswith(".whl"),
                    "anchor wheel filename")
            prior_data = (anchor_dist / prior["filename"]).read_bytes()
            require(sha(prior_data) == prior["sha256"] and native_members(prior_data) == prior["native_members"]
                    and external == external_members(prior["native_members"]), "external native member drift " + platform)
            with zipfile.ZipFile(io.BytesIO(prior_data)) as z:
                previous = entries(z)
            old_meta, = [n for n in previous if n.endswith(".dist-info/METADATA")]
            old_prefix = old_meta.removesuffix("METADATA")
            review = json.loads(previous[old_prefix + "quprs-external-source-review.json"])
            require(review["external_exact_identity"] == external, "anchor external review identity")
            verify_record(previous, old_prefix + "RECORD")
            payload = {}
            for n, h in review["notice_files"].items():
                if n.startswith("third-party/external-candidates/"):
                    data = previous[old_prefix + "licenses/" + n]
                    require(sha(data) == h, "anchor notice digest " + n)
                    payload[n] = data
            require(payload, "anchor external notices")

            with zipfile.ZipFile(io.BytesIO(original)) as src:
                current = entries(src)
                before = dict(current)
                meta, = [n for n in current if n.endswith(".dist-info/METADATA")]
                prefix = meta.removesuffix("METADATA")
                record = prefix + "RECORD"
                verify_record(current, record)
                require(not any(n in current for n in (record + ".jws", record + ".p7s")), "signed wheel")
                registry = json.loads(current[prefix + "quprs-registry-source.json"])
                require(registry["tree"] == tree and registry["source_archive_sha256"] == rust_sha,
                        "registry source binding")
                fields = dict(line.split(": ", 1) for line in
                              current["QuPRS/utils/wmc_tools/quprs-rustc.txt"].decode().splitlines() if ": " in line)
                ver, commit = fields["release"], fields["commit-hash"]
                version_key(ver)
                require(re.fullmatch(r"[0-9a-f]{40}", commit), "wheel compiler identity")
                if ver not in toolchains:
                    docs = {}
                    if om.get("toolchains", {}).get(ver) == commit:
                        for doc in ("COPYRIGHT.html", "COPYRIGHT-library.html"):
                            n = "toolchain/rust-" + ver + "/" + doc
                            data = ht.extractfile(n).read()
                            require(sha(data) == om["sources"][n], "anchor toolchain notice digest")
                            docs[doc] = data
                    else:
                        cmd = ["rustup", "run", ver, "rustc", "-vV"]
                        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                        if proc.returncode != 0:
                            subprocess.run(["rustup", "toolchain", "install", ver, "--profile", "minimal"],
                                           check=True, timeout=300)
                        actual = subprocess.check_output(cmd, text=True, timeout=60)
                        require("commit-hash: " + commit in actual.splitlines(), "Rust distribution commit")
                        sysroot = Path(subprocess.check_output(["rustup", "run", ver, "rustc", "--print", "sysroot"],
                                                               text=True, timeout=60).strip())
                        docs = {doc: (sysroot / "share/doc/rust" / doc).read_bytes()
                                for doc in ("COPYRIGHT.html", "COPYRIGHT-library.html")}
                    toolchains[ver] = (commit, docs)
                require(toolchains[ver][0] == commit, "Rust compiler version collision")
                for n, data in toolchains[ver][1].items():
                    payload["third-party/rust-toolchain/" + ver + "/" + n] = data
                header, sep, body = current[meta].partition(b"\n\n")
                require(sep and ("\nVersion: " + version + "\n").encode() in header + b"\n",
                        "candidate wheel version")
                added = {}
                for n, data in sorted(payload.items()):
                    path = prefix + "licenses/" + n
                    require(path not in current, "duplicate external notice " + n)
                    current[path] = added[path] = data
                    header += b"\nLicense-File: " + n.encode("ascii")
                current[meta] = header + sep + body
                receipt = prefix + "quprs-external-source-review.json"
                require(receipt not in current, "wheel already externally bound")
                current[receipt] = added[receipt] = encode({
                    "tree": tree, "revision": revision, "build_revision": nr["revision"],
                    "historical_final_wheel_sha256": prior["sha256"], "historical_review": review,
                    "original_wheel_sha256": sha(original), "rust_source_sha256": rust_sha,
                    "external_exact_identity": external, "notice_files": {n: sha(b) for n, b in payload.items()},
                    "rust_toolchain": {"version": ver, "commit": commit, "scope": "wheel build compiler copyright"},
                    "distribution_authorized": False})
                buf = io.StringIO(newline="")
                writer = csv.writer(buf, lineterminator="\n")
                for n, data in sorted(current.items()):
                    writer.writerow((n, "", "") if n == record else (n, record_hash(data), len(data)))
                current[record] = buf.getvalue().encode()
                dest = out / wheel.name
                require(not dest.exists(), "duplicate wheel filename")
                with zipfile.ZipFile(dest, "w") as dst:
                    for info in src.infolist():
                        dst.writestr(info, b"" if info.is_dir() else current[info.filename], compresslevel=1)
                    for n, data in sorted(added.items()):
                        write_member(dst, n, data)
                with zipfile.ZipFile(dest) as dst:
                    actual = entries(dst)
                    require(actual == current and all(actual[n] == b for n, b in before.items()
                                                       if n not in (meta, record)), "wheel payload changed")
                    require(all((dst.getinfo(i.filename).external_attr, dst.getinfo(i.filename).create_system)
                                == (i.external_attr, i.create_system) for i in src.infolist()), "wheel modes changed")
                    verify_record(actual, record)
            require(native_members(dest.read_bytes()) == native_hashes, "native member changed")
            rows.append({"platform": platform, "wheel": wheel.name, "versioned_wheel": sha(original),
                         "staged_wheel_sha256": file_sha(dest), "external_unchanged": external,
                         "external_changed": {}, "native_members": native_hashes, "notice_count": len(payload),
                         "rust_toolchain": ver, "added_members": {n: sha(b) for n, b in added.items()}})
    receipt = {"schema": 1, "status": "VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY", "tree": tree,
               "revision": revision, "dev_revision": revision, "build_revision": nr["revision"],
               "rust_source_sha256": rust_sha, "sdist_sha256": nr["sdist"]["sha256"],
               "historical_source_only_sha256": old_sha, "errors": [], "wheels": rows,
               "distribution_authorized": False, "publication_authorized": False}
    (out / "versioned-binding.json").write_bytes(encode(receipt))
    return receipt


def assemble_source_candidate(history, version, tree, binding_path, dist, native, crate, relink, out):
    """Produce a current source-only candidate directly from a signed witness origin.

    This consumes existing staged engineering artifacts, not a Stable Request.
    No chain extension, third-party rebuild, or publication authority is created.
    """
    import gzip
    import tempfile

    a = json.loads(history["approval_raw"])
    old_request = json.loads(history["request_raw"])
    old = check_receipt(a, old_request, history["delivery_raw"])
    require(history["tag"] == "v" + a["version"] and version_key(a["version"]) < version_key(version),
            "historical version order")
    with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
        guide = entries(z)
    require(PROOF not in guide and "external_relink_delta_sha256" not in a["delivery"]
            and "external_relink_delta_sha256" not in old["delivery"], "use original signed witness anchor")
    old_sha = old_request["source_archive"]["sha256"]
    om, omraw = source_inventory(history["source"], old_sha, old_request["engineering_tree"])
    binding_raw = binding_path.read_bytes()
    b = json.loads(binding_raw)
    nr = json.loads((native / "source-candidate.json").read_bytes())
    cr_raw = (crate / "crate-admission.json").read_bytes()
    cr = json.loads(cr_raw)
    rr_raw = (relink / "relink-witness.json").read_bytes()
    rr = json.loads(rr_raw)
    require(b["status"] == "VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY"
            and b["distribution_authorized"] is False and b["publication_authorized"] is False
            and not b["errors"] and b["tree"] == tree and b["historical_source_only_sha256"] == old_sha,
            "current anchor-bound wheel receipt")
    require(nr["status"] == "RUST_SOURCE_CANDIDATE_ONLY" and nr["tree"] == tree
            and nr["distribution_authorized"] is False and nr["publication_authorized"] is False
            and nr["revision"] == b["build_revision"] and b["sdist_sha256"] == nr["sdist"]["sha256"],
            "current source receipt")
    name = nr["archive"]["name"]
    require(Path(name).name == name and name.endswith(".tar.gz"), "native source archive name")
    rust = native / name
    rust_sha = file_sha(rust)
    require(rust_sha == nr["archive"]["sha256"] == b["rust_source_sha256"], "current native source binding")
    require(cr["status"] == "CRATE_ADMISSION_PASS" and cr["tree"] == tree and cr["version"] == version
            and cr["distribution_authorized"] is False and cr["publication_authorized"] is False
            and file_sha(crate / ("quprs-" + version + ".crate")) == cr["sha256"], "current crate binding")
    require(rr["status"] == "QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS" and rr["tree"] == tree
            and rr["source_sha256"] == rust_sha and rr["distribution_authorized"] is False
            and rr["modified_wheel_distributed"] is False, "current native relink")
    rows = b["wheels"]
    require(len(rows) == 4 and {x["platform"] for x in rows} == PLATFORMS
            and len({x["wheel"] for x in rows}) == 4, "current binding inventory")
    r = {"version": version, "engineering_tree": tree,
         "wheels": {x["wheel"]: {"platform": x["platform"], "sha256": x["staged_wheel_sha256"]} for x in rows}}
    members = wheel_delta(old, r, dist)
    witness = guide[WITNESS]
    require(sha(witness) == old["delivery"]["external_relink_witness_sha256"], "anchor witness digest")
    check_witness(witness, old_request["engineering_tree"], old_sha, members)
    require(rr["original_wheel_sha256"] == next(x["versioned_wheel"] for x in rows if x["platform"] == "linux-x64"),
            "native relink wheel binding")
    sums = {}
    for line in (relink / "SHA256SUMS").read_text().splitlines():
        h, n = line.split(None, 1)
        n = n.strip()
        require(Path(n).name == n and n not in sums and digest(h) and file_sha(relink / n) == h,
                "native relink artifact digest")
        sums[n] = h
    require({"original.log", "modified.log", "relink-witness.json"} <= set(sums), "native relink evidence inventory")
    before, after = ((relink / n).read_bytes() for n in ("original.log", "modified.log"))
    require(b"QUPRS_RELINK_API_PASS" in before and b"QUPRS_RELINK_API_PASS" in after
            and b"QUPRS_TEST_ONLY_MPFR_RELINK" not in before and b"QUPRS_TEST_ONLY_MPFR_RELINK" in after,
            "native relink runtime markers")

    prefix = "provenance/v" + version.replace(".", "")
    replace = {"BUILD-INPUTS.md": ("# QuPRS v" + version + " corresponding source candidate\n\n"
               "Current first-party and locked vendor inputs; unchanged external source retained from "
               + history["tag"] + ". Review only; no distribution authorization.\n").encode(),
               "provenance/rust-receipt.json": encode(nr),
               "provenance/versioned-binding.json": binding_raw,
               "rust/quprs-native-rust-source-candidate.tar.gz": rust,
               "provenance/v" + a["version"].replace(".", "") + "-source-only-manifest.json": omraw,
               prefix + "-crate-admission.json": cr_raw, prefix + "-relink-witness.json": rr_raw}
    retained = {n: h for n, h in om["sources"].items() if n not in REPLACED_SOURCE}
    toolchains = dict(om.get("toolchains", {}))
    for row in rows:
        platform = row["platform"]
        old_row = next(x for x in old["wheels"].values() if x["platform"] == platform)
        with zipfile.ZipFile(dist / row["wheel"]) as z:
            e = entries(z)
        metadata, = [n for n in e if n.endswith(".dist-info/METADATA")]
        review = json.loads(e[metadata.removesuffix("METADATA") + "quprs-external-source-review.json"])
        require(review["tree"] == tree and review["distribution_authorized"] is False
                and review["rust_source_sha256"] == rust_sha
                and review["historical_final_wheel_sha256"] == old_row["sha256"]
                and review["original_wheel_sha256"] == row["versioned_wheel"]
                and review["external_exact_identity"] == members[platform], "anchor-bound external notice receipt")
        ver, commit = (review["rust_toolchain"][k] for k in ("version", "commit"))
        version_key(ver)
        require(re.fullmatch(r"[0-9a-f]{40}", commit) and toolchains.get(ver, commit) == commit,
                "Rust toolchain identity")
        toolchains[ver] = commit
        for doc in ("COPYRIGHT.html", "COPYRIGHT-library.html"):
            rel = "third-party/rust-toolchain/" + ver + "/" + doc
            data = e[metadata.removesuffix("METADATA") + "licenses/" + rel]
            require(sha(data) == review["notice_files"][rel], "toolchain notice digest")
            n = "toolchain/rust-" + ver + "/" + doc
            if n in retained:
                require(retained[n] == sha(data), "retained toolchain notice drift")
            else:
                require(replace.get(n, data) == data, "toolchain notice collision")
                replace[n] = data

    require(not set(retained) & set(replace), "source collision")
    inventory = {**retained, **{n: file_sha(v) if isinstance(v, Path) else sha(v) for n, v in replace.items()}}
    manifest = {"schema": 1, "status": "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY", "tree": tree,
                "revision": b["revision"], "build_revision": b["build_revision"],
                "historical_source_tree": om["tree"], "historical_source_only_sha256": old_sha,
                "rust_source_sha256": rust_sha, "sources": inventory,
                "external_exact_identity": sum(map(len, members.values())),
                "staged_wheels": {x["platform"]: x["staged_wheel_sha256"] for x in rows},
                "toolchains": toolchains, "distribution_authorized": False, "publication_authorized": False,
                "pending": ["Final Delivery", "source and relink review", "owner authorization"]}
    source_delta(om, omraw, manifest, a["version"], version, old_sha)
    raw = encode(manifest)
    require(not out.exists(), "source candidate output already exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".source-candidate-", dir=out.parent) as tmp:
        stage = Path(tmp) / "source"
        stage.mkdir()
        dest = stage / ("quprs-v" + version + "-source-only-candidate.tar.gz")
        with dest.open("wb") as f, gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0, compresslevel=1) as gz, tarfile.open(fileobj=gz, mode="w|") as tar:
            def add(n, stream, size):
                info = tarfile.TarInfo(n)
                info.mode, info.size = 0o644, size
                tar.addfile(info, stream)
            with tarfile.open(history["source"], "r|gz") as historical:
                for member in historical:
                    if member.name in retained:
                        add(member.name, historical.extractfile(member), member.size)
            for n, v in sorted(replace.items()):
                if isinstance(v, Path):
                    with v.open("rb") as stream:
                        add(n, stream, v.stat().st_size)
                else:
                    add(n, io.BytesIO(v), len(v))
            add("source-only-manifest.json", io.BytesIO(raw), len(raw))
        h = file_sha(dest)
        require(source_inventory(dest, h, tree) == (manifest, raw), "source candidate replay")
        (stage / "versioned-source-only-manifest.json").write_bytes(raw)
        (stage / "SHA256SUMS").write_text(h + "  " + dest.name + "\n")
        stage.rename(out)
    print("SOURCE_DELTA_CANDIDATE_PASS", len(retained), len(inventory), h, flush=True)
    return manifest


def main():
    import argparse
    import tempfile
    from prepare_admitted_release import api
    from release_version import verify_source

    p = argparse.ArgumentParser(description="Bind wheel notices and assemble source from an original signed witness")
    p.add_argument("--anchor-tag", required=True)
    for flag in ("packages", "native", "crate", "relink", "out"):
        p.add_argument("--" + flag, type=Path, required=True)
    args = p.parse_args()
    version, _ = verify_source()
    version_key(version)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
    require(re.fullmatch(r"v\d+\.\d+\.\d+", args.anchor_tag), "stable witness anchor tag required")
    ref = api("git/ref/tags/" + args.anchor_tag)
    require(ref["object"]["type"] == "tag", "signed annotated witness anchor required")
    obj = ref["object"]["sha"]
    commit = api("git/tags/" + obj)["object"]["sha"]
    out = args.out.resolve()
    require(not out.exists(), "candidate output already exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="quprs-source-anchor-") as tmp, tempfile.TemporaryDirectory(
            prefix=".release-candidate-", dir=out.parent) as work:
        history = load_history(args.anchor_tag, commit, obj, Path(tmp))
        with zipfile.ZipFile(io.BytesIO(history["guide"])) as z:
            require(PROOF not in entries(z), "use original signed witness anchor")
        old = json.loads(history["delivery_raw"])
        release = api("releases/tags/" + args.anchor_tag)
        for name, row in old["wheels"].items():
            public_asset(release, args.anchor_tag, name, row["sha256"], Path(tmp))
        stage = Path(work) / "candidate"
        stage.mkdir()
        dist = stage / "binding"
        binding = bind_external_wheels(history, version, tree, revision, args.packages, args.native, Path(tmp), dist)
        assemble_source_candidate(history, version, tree, dist / "versioned-binding.json", dist,
                                  args.native, args.crate, args.relink, stage / "source")
        # Preserve the existing publisher binding archive layout.
        for row in binding["wheels"]:
            platform_dir = dist / row["platform"]
            platform_dir.mkdir()
            (dist / row["wheel"]).rename(platform_dir / row["wheel"])
        stage.rename(out)


if __name__ == "__main__":
    main()
