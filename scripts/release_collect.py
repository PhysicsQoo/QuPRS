"""Read-only release evidence verification. API responses must originate from trusted GitHub.

No authority is granted here. The caller selects allowed producer identities and
obtains authenticated API responses; saved response snapshots are replay evidence.
"""
import hashlib
import io
from pathlib import PurePosixPath
import tarfile
import zipfile

from release_evidence import digest, load, require, sha


def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def safe(name):
    p = PurePosixPath(name)
    return (bool(p.parts) and not p.is_absolute() and p.as_posix() == name
            and not any(x in ("..", ".git") for x in p.parts)
            and not any(c in name for c in "\\\r\n\0"))


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked_zip(path, pin, artifact, run, repository, producer):
    """Verify immutable ZIP and exact successful same-repository producer.

    producer is a trusted policy input (head SHA, workflow path, repository ID),
    never inferred from the artifact itself. Does not authorize a release.
    """
    require(type(pin["artifact_id"]) is int and type(pin["run_id"]) is int
            and digest(pin["zip_sha256"]), "artifact pin")
    require(artifact["id"] == pin["artifact_id"] and artifact["expired"] is False
            and artifact["digest"] == "sha256:" + pin["zip_sha256"], "artifact metadata")
    link = artifact["workflow_run"]
    require(link["id"] == run["id"] == pin["run_id"] and link["head_sha"] == run["head_sha"]
            == producer["head_sha"] and run["path"] == producer["path"], "producer identity")
    require(run["repository"]["full_name"] == run["head_repository"]["full_name"] == repository
            and link["repository_id"] == link["head_repository_id"] == producer["repository_id"], "repository identity")
    require(run["status"] == "completed" and run["conclusion"] == "success", "producer not successful")
    require(file_sha(path) == pin["zip_sha256"], "artifact bytes")
    return open_zip(path)


def open_zip(source):
    z = zipfile.ZipFile(source)
    try:
        names = z.namelist()
        require(len(names) == len(set(names)), "duplicate ZIP member")
        for i in z.infolist():
            require(safe(i.filename.rstrip("/")) and (i.external_attr >> 16) & 0o170000 != 0o120000,
                    "unsafe ZIP member")
    except Exception:
        z.close()
        raise
    return z


def read(z, name, expected=None):
    require(z.namelist().count(name) == 1, "missing or duplicate " + name)
    data = z.read(name)
    if expected is not None:
        require(digest(expected) and sha(data) == expected, "member digest " + name)
    return data


def approval(data, blob, tag_ref, tag, ancestry, release, expected_tag, expected_commit, expected_object):
    """Bind historical approval to a pinned verified annotated tag and main ancestry.

    blob must be read by commit SHA through the trusted API, not from a PR.
    GitHub verification is used, not local cryptographic signature verification.
    """
    require(tag_ref["ref"] == "refs/tags/" + expected_tag and tag_ref["object"]["type"] == "tag"
            and tag_ref["object"]["sha"] == tag["sha"] == expected_object, "tag identity")
    require(tag["tag"] == expected_tag and tag["object"]["type"] == "commit"
            and tag["object"]["sha"] == expected_commit and tag["verification"]["verified"] is True
            and tag["verification"]["reason"] == "valid", "unverified signed tag")
    require(ancestry["status"] in ("ahead", "identical") and ancestry["behind_by"] == 0,
            "tag outside protected-main ancestry")
    require(blob["commit"] == expected_commit and blob["path"] == "releases/stable-request.json"
            and git_blob(data) == blob["sha"], "approval Git blob")
    a = load(data)
    require("v" + a["version"] == expected_tag and a["distribution_authorized"] is True
            and a["publication_authorized"] is True and all(a[k] == "PASS" for k in
            ("license_review", "corresponding_source_review", "relink_review"))
            and isinstance(a["review_reference"], str) and a["review_reference"].strip(), "historical approval")
    require(release["tag_name"] == expected_tag and release["draft"] is False
            and release["prerelease"] is False, "historical release")
    assets = release["assets"]
    require(len({x["name"] for x in assets}) == len(assets), "duplicate release asset")
    assets = {x["name"]: x["digest"] for x in assets}
    pins = {"release-request.json": a["request"]["sha256"],
            "final-delivery-candidate.json": a["delivery"]["sha256"],
            f"quprs-{expected_tag}-source-delivery.zip": a["delivery"]["guide_sha256"],
            f"quprs-{expected_tag}-browser-delivery-candidate.zip": a["delivery"]["browser_sha256"]}
    require(all(digest(h) and assets.get(n) == "sha256:" + h for n, h in pins.items()), "release asset binding")
    return a


def source_members(data, manifest, expected):
    require(sha(data) == expected, "source archive digest")
    members = manifest["sources"]
    require(isinstance(members, dict) and members and all(safe(n) and digest(h) for n, h in members.items()), "source manifest")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        ms = t.getmembers()
        require(len(ms) == len(members) + 1 and {m.name for m in ms} == set(members) | {"source-only-manifest.json"}
                and all(m.isfile() and safe(m.name) for m in ms), "source archive inventory")
        require(load(t.extractfile("source-only-manifest.json").read()) == manifest, "embedded source manifest")
        for n, h in members.items():
            require(hashlib.file_digest(t.extractfile(n), "sha256").hexdigest() == h, "source member " + n)
    return dict(members)


def native_members(data):
    with open_zip(io.BytesIO(data)) as z:
        result = {}
        for n in z.namelist():
            if n.endswith("/"):
                continue
            with z.open(n) as f:
                magic = f.read(4)
            if magic == b"\x7fELF" or magic.hex() in {"feedface", "feedfacf", "cefaedfe", "cffaedfe", "cafebabe", "bebafeca", "cafebabf", "bfbafeca"}:
                result[n] = sha(z.read(n))
        return result


def compare_external(old, new, old_expected, new_expected, source_old, source_new, source_inventory):
    """Compare actual native bytes and an explicitly reviewed source closure.

    Scope intentionally excludes policy/toolchain/current recipient recipe approval.
    Equality is a delta fact, not a full Evidence Planner REUSE decision.
    """
    a, b = native_members(old), native_members(new)
    require(a == old_expected and b == new_expected, "native member receipt mismatch")
    a = {n: h for n, h in a.items() if "_pathsum_rust" not in n}
    b = {n: h for n, h in b.items() if "_pathsum_rust" not in n}
    require(a and b and source_inventory and len(set(source_inventory)) == len(source_inventory), "empty or duplicate scope")
    require(all(n in source_old and n in source_new for n in source_inventory), "source closure missing")
    return {"binary_equal": a == b, "source_equal": all(source_old[n] == source_new[n] for n in source_inventory),
            "binary_count": len(b), "source_count": len(source_inventory), "binary": b,
            "status": "DELTA_FACTS_ONLY", "distribution_authorized": False, "publication_authorized": False}


def tar_inventory(stream, metadata=None, root=None):
    """Hash regular members without extracting untrusted archive paths."""
    result, seen = {}, set()
    with tarfile.open(fileobj=stream, mode='r|gz') as t:
        for m in t:
            require(safe(m.name) and m.name not in seen and (m.isfile() or m.isdir()), 'unsafe tar member')
            require(root is None or m.name == root or m.name.startswith(root + '/'), 'source root')
            seen.add(m.name)
            if m.isfile():
                with t.extractfile(m) as f:
                    if metadata is not None and (m.name.endswith(('/.cargo-checksum.json', '/rust/Cargo.lock')) or m.name in ('native-source/source-candidate.json', 'native-source/rawmocs-release.json')):
                        require(m.size <= 16 * 1024 * 1024, 'oversized source metadata')
                        metadata[m.name] = f.read()
                        result[m.name] = sha(metadata[m.name])
                    else:
                        result[m.name] = hashlib.file_digest(f, 'sha256').hexdigest()
    return result


def source_member_facts(sdist_stream, source_stream, receipt, sdist):
    """Compare expanded source and locked vendor files, using pinned archive streams."""
    import tomllib
    metadata = {}
    members = tar_inventory(source_stream, metadata, root='native-source')
    project = 'native-source/' + sdist['name'].removesuffix('.tar.gz')
    lock_name = project + '/rust/Cargo.lock'
    require(members.get('native-source/' + sdist['name']) == receipt['sdist']['sha256']
            and members.get(lock_name) == receipt['lock_sha256'], 'embedded sdist or lock mismatch')
    original = tar_inventory(sdist_stream)
    require(original and all(members.get('native-source/' + n) == h for n, h in original.items())
            and {n.removeprefix('native-source/') for n in members if n.startswith(project + '/')} == set(original),
            'expanded source differs from sdist')
    require({'native-source/source-candidate.json', 'native-source/rawmocs-release.json', lock_name} <= metadata.keys(), 'missing source metadata')
    embedded = load(metadata['native-source/source-candidate.json'])
    require(embedded == {k: v for k, v in receipt.items() if k != 'archive'}, 'embedded source receipt')
    packages = tomllib.loads(metadata[lock_name].decode())['package']
    require(all(not p.get('source') or p['source'].startswith('registry+') for p in packages), 'unsupported source closure')
    registry = {p['name'] + '-' + p['version']: p for p in packages if p.get('source', '').startswith('registry+')}
    require(len(registry) == receipt['registry_count'] == sum(p.get('source', '').startswith('registry+') for p in packages), 'registry inventory')
    vendor = 'native-source/vendor/'
    vendor_files = {}
    for n, h in members.items():
        if n.startswith(vendor):
            package_name, sep, rel = n[len(vendor):].partition('/')
            require(sep and rel, 'invalid vendor member')
            vendor_files.setdefault(package_name, {})[rel] = h
    require(set(vendor_files) == set(registry), 'vendor package inventory')
    for name, p in registry.items():
        prefix = vendor + name + '/'
        require(prefix + '.cargo-checksum.json' in metadata, 'missing vendor checksum')
        checks = load(metadata[prefix + '.cargo-checksum.json'])
        files = {n: h for n, h in vendor_files[name].items() if n != '.cargo-checksum.json'}
        require(digest(p['checksum']) and checks['package'] == p['checksum'] and checks['files'] == files,
                'vendor checksum mismatch: ' + name)
    pin = load(metadata['native-source/rawmocs-release.json'])
    raw = [p for p in registry.values() if p['name'] == 'rawmocs']
    require(len(raw) == 1 and raw[0]['version'] == pin['version'] == receipt['rawmocs_version']
            and raw[0]['checksum'] == pin['assets']['rawmocs-' + pin['version'] + '.crate']['sha256'], 'RaWMoCS source pin')
    notices = {}
    for n, h in members.items():
        if n.startswith(vendor):
            p = PurePosixPath(n)
            if p.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE', 'COPYRIGHT', 'AUTHORS')) and p.suffix.lower() not in ('.rs', '.c', '.h', '.py'):
                notices['third-party/registry/' + n[len(vendor):]] = h
    require(notices, 'missing registry notices')
    return notices
