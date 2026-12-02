"""Seal exact evidence and distribution bytes against an externally pinned policy.

A seal is a deterministic admission receipt, not a signature or owner approval.
The trusted caller must establish policy completeness, source tree, acquisition
pins and historical approval independently of the candidate.
"""
import hashlib
import re
from contextlib import ExitStack

from release_collect import open_zip, safe
from release_evidence import DIMENSIONS, canonical, digest, load, plan, require, sha


def git_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def inventory(value):
    require(isinstance(value, dict) and value and all(isinstance(k, str) and k and k.strip() == k
                                                    for k in value), "invalid inventory")
    return value


def witness(data, name, key, checks, head=None, tree=None):
    row = load(data)
    require(set(row) == {"schema", "component", "evidence_key", "head_sha", "tree_sha", "checks"}
            and type(row["schema"]) is int and row["schema"] == 1, "witness schema")
    require(row["component"] == name and row["evidence_key"] == key
            and git_sha(row["head_sha"]) and git_sha(row["tree_sha"]), "witness identity")
    require(head is None or (row["head_sha"], row["tree_sha"]) == (head, tree), "fresh witness source")
    require(row["checks"] == {check: "PASS" for check in checks}, "required checks not PASS")
    return {"sha256": sha(data), "head_sha": row["head_sha"], "tree_sha": row["tree_sha"]}


def seal(policy, trusted_policy_sha, acquisitions, historical=None, historical_witnesses=None):
    require(digest(trusted_policy_sha) and sha(canonical(policy)) == trusted_policy_sha, "untrusted policy")
    fields = {"schema", "repository", "head_sha", "tree_sha", "acquisitions", "components", "assets", "historical"}
    require(set(policy) in (fields, fields | {"acquisition_heads"}) and type(policy["schema"]) is int
            and policy["schema"] == 1, "seal policy schema")
    head, tree = policy["head_sha"], policy["tree_sha"]
    require(git_sha(head) and git_sha(tree), "source identity")
    pins = inventory(policy["acquisitions"])
    require(set(acquisitions) == set(pins), "acquisition inventory")
    heads = policy.get("acquisition_heads", {label: head for label in pins})
    require(set(heads) == set(pins) and all(git_sha(v) for v in heads.values())
            and ("ready" not in heads or heads["ready"] == head), "acquisition head inventory")
    prior = policy["historical"]
    if prior is None:
        require(historical is None and not historical_witnesses, "unrequested history")
        historical_pin = None
    else:
        require(set(prior) == {"receipt_sha256", "approval_sha256"} and historical is not None
                and digest(prior["approval_sha256"]) and historical["approval_sha256"] == prior["approval_sha256"],
                "historical approval binding")
        historical_pin = prior["receipt_sha256"]
    historical_witnesses = historical_witnesses or {}
    with ExitStack() as stack:
        archives, hashes = {}, {}
        for label, pin in pins.items():
            require(digest(pin), "acquisition pin")
            folder = acquisitions[label]
            receipt = load((folder / "acquisition-receipt.json").read_bytes())
            require(sha(canonical(receipt)) == pin and type(receipt["schema"]) is int
                    and receipt["schema"] == 1 and receipt["status"] == "ACQUIRED_ONLY"
                    and receipt["repository"] == policy["repository"] and receipt["head_sha"] == heads[label]
                    and receipt["distribution_authorized"] is False and receipt["publication_authorized"] is False,
                    "acquisition binding")
            rows = receipt["artifacts"]
            require(isinstance(rows, list) and rows and len({r["id"] for r in rows}) == len(rows), "artifact inventory")
            for row in rows:
                aid = row["id"]
                require(type(aid) is int and aid > 0 and digest(row["zip_sha256"]), "artifact identity")
                stream = stack.enter_context((folder / f"{aid}.zip").open("rb"))
                require(hashlib.file_digest(stream, "sha256").hexdigest() == row["zip_sha256"], "artifact bytes changed")
                stream.seek(0)
                archives[label, aid] = stack.enter_context(open_zip(stream))

        def member(ref):
            require(isinstance(ref, list) and len(ref) == 3, "member reference")
            label, aid, path = ref
            require(type(aid) is int and isinstance(path, str) and safe(path)
                    and (label, aid) in archives, "unknown artifact member")
            z = archives[label, aid]
            require(path in z.namelist() and not z.getinfo(path).is_dir(), "missing member: " + path)
            return z, path

        def member_hash(ref):
            z, path = member(ref)
            key = tuple(ref)
            if key not in hashes:
                with z.open(path) as stream:
                    hashes[key] = hashlib.file_digest(stream, "sha256").hexdigest()
            return hashes[key]

        def witness_bytes(ref):
            z, path = member(ref)
            require(z.getinfo(path).file_size <= 1024 * 1024, "oversized witness")
            return z.read(path)

        components = inventory(policy["components"])
        identities = {}
        for name, row in components.items():
            require(set(row) == {"closure", "checks", "fresh_witness"}, "component policy")
            closure, checks = row["closure"], row["checks"]
            require(set(closure) == set(DIMENSIONS), "incomplete closure")
            require(isinstance(checks, list) and checks and all(isinstance(c, str) and c for c in checks)
                    and len(checks) == len(set(checks)), "check inventory")
            identities[name] = {kind: {key: member_hash(ref) for key, ref in inventory(closure[kind]).items()}
                                for kind in DIMENSIONS}
        planned = plan({"schema": 1, "components": identities}, historical, historical_pin)
        admitted, used = {}, set()
        for name, row in components.items():
            result = planned["components"][name]
            key = result["evidence_key"]
            ref = row["fresh_witness"]
            if ref is not None:
                evidence = witness(witness_bytes(ref), name, key, row["checks"], head, tree)
                mode = "FRESH"
            else:
                require(result["status"] == "REUSE" and name in historical_witnesses, "missing fresh evidence: " + name)
                data = historical_witnesses[name]
                require(sha(data) == result["historical_witness_sha256"], "historical witness bytes")
                evidence = witness(data, name, key, row["checks"])
                used.add(name)
                mode = "REUSE"
            admitted[name] = {"mode": mode, "identity": identities[name], "evidence_key": key,
                              "checks": sorted(row["checks"]), "witness": evidence}
        require(set(historical_witnesses) == used, "unused historical witness")
        covered_assets = {tuple(ref) for row in components.values() for ref in row["closure"]["binary"].values()}
        assets = {}
        for name, ref in inventory(policy["assets"]).items():
            require(safe(name) and "/" not in name, "invalid distribution name")
            z, path = member(ref)
            require(tuple(ref) in covered_assets, "distribution outside validated binary closure")
            require(path.rsplit("/", 1)[-1] == name, "distribution filename mismatch")
            assets[name] = {"sha256": member_hash(ref), "bytes": z.getinfo(path).file_size, "member": ref}
    return {"schema": 1, "status": "ADMISSION_SEALED", "repository": policy["repository"],
            "head_sha": head, "tree_sha": tree, "policy_sha256": trusted_policy_sha,
            "acquisition_pins": pins, "historical": prior, "components": admitted, "assets": assets,
            "distribution_authorized": False, "publication_authorized": False}


def verify_staged_delivery(receipt, pin, repository, revision, tree, version, out, wheel_names):
    """Read back exact final assets of an independently reviewed seal.

    The signed release request pins the seal and its policy. This is not the
    seal producer, and never grants approval or replaces license/relink gates.
    """
    require(set(pin) == {"artifact_id", "run_id", "zip_sha256", "sha256", "policy_sha256"}
            and all(type(pin[k]) is int and pin[k] > 0 for k in ("artifact_id", "run_id"))
            and all(digest(pin[k]) for k in ("zip_sha256", "sha256", "policy_sha256")), "admission seal pin")
    require(sha(canonical(receipt)) == pin["sha256"], "approved seal digest")
    require(type(receipt["schema"]) is int and receipt["schema"] == 1
            and receipt["status"] == "ADMISSION_SEALED"
            and receipt["repository"] == repository and receipt["head_sha"] == revision
            and receipt["tree_sha"] == tree and receipt["policy_sha256"] == pin["policy_sha256"]
            and receipt["distribution_authorized"] is False and receipt["publication_authorized"] is False,
            "seal source or policy identity")
    count = verify_staged_assets(receipt, version, out, wheel_names)
    return {"status": "SEALED_DELIVERY_VERIFIED_ONLY", "seal_sha256": pin["sha256"], "assets": count,
            "distribution_authorized": False, "publication_authorized": False}


def verify_staged_assets(receipt, version, out, wheel_names):
    """Compare staged delivery bytes without manufacturing an artifact pin."""
    require(isinstance(wheel_names, (list, tuple, set)) and len(wheel_names) == 4
            and len(set(wheel_names)) == 4 and all(safe(n) and "/" not in n and n.endswith(".whl") for n in wheel_names),
            "sealed wheel inventory")
    python = set(wheel_names) | {f"quprs-{version}.tar.gz"}
    native = {f"quprs-{version}.crate"}
    source = {f"quprs-v{version}-source-only-candidate.tar.gz", f"quprs-v{version}-source-delivery.zip",
              f"quprs-v{version}-browser-delivery-candidate.zip"}
    expected = python | native | source
    require(set(receipt["assets"]) == expected and receipt["components"], "sealed delivery inventory")
    for folder, names, auxiliary in (("python", python, set()),
                                      ("native", native, {"SHA256SUMS", "rust-toolchain.txt"}),
                                      ("source", source, {"release-request.json", "final-delivery-candidate.json"})):
        directory = out / folder
        require(directory.is_dir() and not directory.is_symlink(), "staged directory")
        require({p.name for p in directory.iterdir()} == names | auxiliary, "staged delivery inventory: " + folder)
        for name in names | auxiliary:
            p = directory / name
            require(p.is_file() and not p.is_symlink(), "staged regular file: " + name)
            if name in auxiliary:
                continue
            row = receipt["assets"][name]
            require(set(row) == {"sha256", "bytes", "member"} and digest(row["sha256"])
                    and type(row["bytes"]) is int and row["bytes"] > 0 and p.stat().st_size == row["bytes"],
                    "sealed asset size: " + name)
            with p.open("rb") as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == row["sha256"], "sealed asset digest: " + name)
    return len(expected)


def verify_publisher_partition(receipt, pin, repository, version, directory, partition):
    """Recheck a single publisher's exact downloaded distribution inventory."""
    require(sha(canonical(receipt)) == pin['sha256'] and receipt['policy_sha256'] == pin['policy_sha256'],
            'approved seal digest or policy')
    require(type(receipt['schema']) is int and receipt['schema'] == 1 and receipt['status'] == 'ADMISSION_SEALED'
            and receipt['repository'] == repository and receipt['distribution_authorized'] is False
            and receipt['publication_authorized'] is False, 'seal identity')
    assets = receipt['assets']
    wheels = {n for n in assets if n.endswith('.whl')}
    require(len(wheels) == 4 and all(safe(n) and '/' not in n and n.startswith(f'quprs-{version}-') for n in wheels),
            'sealed wheel inventory')
    groups = {'python': wheels | {f'quprs-{version}.tar.gz'}, 'native': {f'quprs-{version}.crate'},
              'source': {f'quprs-v{version}-source-only-candidate.tar.gz', f'quprs-v{version}-source-delivery.zip',
                         f'quprs-v{version}-browser-delivery-candidate.zip'}}
    require(set(assets) == set().union(*groups.values()) and receipt['components'], 'sealed delivery inventory')
    auxiliary = {'python': set(), 'native': {'SHA256SUMS', 'rust-toolchain.txt'},
                 'source': {'release-request.json', 'final-delivery-candidate.json', 'admission-seal.json',
                            'source-guide-url.txt', 'source-delivery-url.txt'}}
    require(partition in groups, 'unknown publisher partition')
    names = groups[partition]
    require(directory.is_dir() and not directory.is_symlink()
            and {p.name for p in directory.iterdir()} == names | auxiliary[partition], 'publisher partition inventory')
    for name in names | auxiliary[partition]:
        path = directory / name
        require(path.is_file() and not path.is_symlink(), 'publisher regular file: ' + name)
        if name not in names:
            continue
        row = assets[name]
        require(type(row['bytes']) is int and row['bytes'] > 0 and path.stat().st_size == row['bytes']
                and digest(row['sha256']), 'publisher asset size: ' + name)
        with path.open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256'], 'publisher asset digest: ' + name)
    return len(names)
