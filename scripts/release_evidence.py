"""Pure, version-independent evidence planning. Never grants publication authority."""
import hashlib
import json
import re

DIMENSIONS = ("binary", "source", "recipe", "toolchain", "policy")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON key: " + key)
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def identity(value):
    require(isinstance(value, dict) and set(value) == set(DIMENSIONS), "incomplete identity")
    for kind, members in value.items():
        require(isinstance(members, dict) and members, "empty identity: " + kind)
        require(all(isinstance(n, str) and n.strip() == n and n and digest(h)
                    for n, h in members.items()), "invalid identity: " + kind)
    return sha(canonical(value))


def plan(candidate, historical, trusted_pin):
    """Plan reuse from independently verified inputs; the caller owns trust acquisition.

    trusted_pin must come from verified protected release approval, not candidate data.
    A receipt pin authenticates the historical record; it is not current authorization.
    This pure function cannot authenticate a signed tag or inspect artifact bytes.
    """
    require(isinstance(candidate, dict) and set(candidate) == {"schema", "components"}
            and type(candidate["schema"]) is int and candidate["schema"] == 1, "candidate schema")
    components = candidate["components"]
    require(isinstance(components, dict) and components, "component inventory")
    require(all(isinstance(n, str) and n and n.strip() == n for n in components), "component name")
    keys = {n: identity(v) for n, v in components.items()}
    prior = {}
    if historical is not None:
        require(digest(trusted_pin) and sha(canonical(historical)) == trusted_pin, "untrusted historical receipt")
        require(isinstance(historical, dict) and set(historical) == {"schema", "components", "approval_sha256"}
                and type(historical["schema"]) is int and historical["schema"] == 1
                and digest(historical["approval_sha256"]), "historical schema")
        prior = historical["components"]
        require(isinstance(prior, dict) and prior, "historical inventory")
        for n, row in prior.items():
            require(isinstance(n, str) and n and n.strip() == n and isinstance(row, dict)
                    and set(row) == {"identity", "witness_sha256", "status"}
                    and row["status"] == "PASS" and digest(row["witness_sha256"]), "invalid historical evidence")
            identity(row["identity"])
    else:
        require(trusted_pin is None, "missing historical receipt")
    rows = {}
    for name, current in sorted(components.items()):
        old = prior.get(name)
        changed = [d for d in DIMENSIONS if old and current[d] != old["identity"][d]]
        status = "BLOCKED" if old is None else "REVALIDATE" if changed else "REUSE"
        rows[name] = {"status": status, "evidence_key": keys[name], "changed_dimensions": changed,
                      "historical_witness_sha256": old["witness_sha256"] if status == "REUSE" else None}
    return {"schema": 1, "status": "EVIDENCE_PLAN_ONLY", "components": rows,
            "historical_receipt_sha256": trusted_pin, "distribution_authorized": False,
            "publication_authorized": False}
