"""Check native-source, notice, linkage and crate evidence against exact packages.

This is a content-binding check, not a complete corresponding-source review,
relink witness, or five-dimensional reuse decision.
"""
import hashlib
import re
import tarfile
from contextlib import contextmanager
from pathlib import PurePosixPath

from release_candidate_policy import PLATFORMS, transport_name
from release_collect import open_zip, safe
from release_evidence import canonical, digest, load, require, sha
from release_package_matrix import verify_matrix


def hash_member(z, name):
    require(name in z.namelist() and not z.getinfo(name).is_dir(), "missing member: " + name)
    with z.open(name) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_member(z, name, limit=16*1024*1024):
    require(name in z.namelist() and not z.getinfo(name).is_dir()
            and z.getinfo(name).file_size <= limit, "invalid JSON member: " + name)
    return load(z.read(name))


def source_notices(stream, receipt, sdist):
    """Recover notice hashes from the actual source tar, not a manifest claim."""
    notices, seen, embedded = {}, set(), {}
    with tarfile.open(fileobj=stream, mode="r|gz") as tar:
        for row in tar:
            name = row.name.rstrip("/")
            require(safe(name) and name not in seen and (row.isfile() or row.isdir()), "unsafe source tar member")
            seen.add(name)
            path = PurePosixPath(name)
            require(path.parts[0] == "native-source", "source root")
            if not row.isfile():
                continue
            if name == "native-source/" + sdist["name"]:
                require(hashlib.file_digest(tar.extractfile(row), "sha256").hexdigest() == sdist["sha256"], "embedded sdist mismatch")
                embedded["sdist"] = True
            elif name == "native-source/source-candidate.json":
                require(row.size <= 1024*1024, "oversized source receipt")
                require(canonical(load(tar.extractfile(row).read())) == canonical({k:v for k,v in receipt.items() if k != "archive"}), "embedded source receipt mismatch")
                embedded["receipt"] = True
            elif path.parts[:2] == ("native-source", "vendor") and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT", "AUTHORS")) and path.suffix.lower() not in (".rs", ".c", ".h", ".py"):
                notices["third-party/registry/" + PurePosixPath(*path.parts[2:]).as_posix()] = hashlib.file_digest(tar.extractfile(row), "sha256").hexdigest()
    require(set(embedded) == {"sdist", "receipt"} and notices, "incomplete native source evidence")
    return notices


def native_hashes(z):
    result = {}
    for n in z.namelist():
        if n.endswith("/"):
            continue
        with z.open(n) as stream:
            magic = stream.read(4)
            if magic == b"\x7fELF" or magic.hex() in {"feedface", "feedfacf", "cefaedfe", "cffaedfe", "cafebabe", "bebafeca", "cafebabf", "bfbafeca"}:
                h = hashlib.sha256(magic)
                while chunk := stream.read(1024*1024):
                    h.update(chunk)
                result[n] = h.hexdigest()
    require(sum("_pathsum_rust" in n for n in result) == 1, "native extension inventory")
    return result


def verify_native_chain(folder, request, trusted_request_sha):
    matrix = verify_matrix(folder, request, trusted_request_sha)
    acquisition = load((folder / "acquisition-receipt.json").read_bytes())
    require(sha(canonical(acquisition)) == matrix["acquisition_sha256"], "acquisition changed")
    rows = {r["name"]: r for r in acquisition["artifacts"]}
    def selected(logical):
        found = [r for n,r in rows.items() if n == transport_name(logical, r["producer_attempt"])]
        require(len(found) == 1, "missing native evidence slot: " + logical)
        return found[0]
    @contextmanager
    def archive(row):
        with (folder / f"{row['id']}.zip").open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == row["zip_sha256"], "acquired ZIP changed")
            f.seek(0)
            with open_zip(f) as z:
                yield z
    def asset(row):
        matches = [a for a in matrix["assets"].values() if a["artifact_id"] == row["id"]]
        require(len(matches) == 1, "missing matrix asset")
        return matches[0]
    tree, revision = matrix["tree"], matrix["revision"]
    sdist_row = selected("all-builds-dist-sdist")
    sdist = asset(sdist_row)
    source = selected("quprs-native-rust-source-candidate")
    notice = selected("quprs-registry-notice-payload")
    require(all((r["job_id"], r["producer_attempt"]) == (sdist_row["job_id"], sdist_row["producer_attempt"]) for r in (source, notice)), "sdist sibling producer mismatch")
    with archive(source) as z:
        r = json_member(z, "source-candidate.json")
        require(type(r["schema"]) is int and r["schema"] == 1 and r["status"] == "RUST_SOURCE_CANDIDATE_ONLY"
                and r["revision"] == revision and r["tree"] == tree and r["distribution_authorized"] is False
                and r["publication_authorized"] is False and r["sdist"] == {k:sdist[k] for k in ("name", "sha256")}
                and digest(r["lock_sha256"]) and isinstance(r["rustc"], str) and r["rustc"].strip()
                and isinstance(r["rawmocs_version"], str) and r["rawmocs_version"], "source receipt identity")
        name = "quprs-native-rust-source-candidate.tar.gz"
        require(set(z.namelist()) == {name, "source-candidate.json"} and r["archive"]["name"] == name, "source ZIP inventory")
        source_sha = hash_member(z, name)
        require(r["archive"]["sha256"] == source_sha, "source archive mismatch")
        with z.open(name) as stream:
            notices = source_notices(stream, r, sdist)
    with archive(notice) as z:
        require(z.namelist() == ["notices.zip"], "notice ZIP inventory")
        notice_sha = hash_member(z, "notices.zip")
        with z.open("notices.zip") as stream, open_zip(stream) as inner:
            manifest = json_member(inner, "manifest.json")
            expected = dict(schema=1, status="REGISTRY_NOTICES_CANDIDATE_ONLY", tree=tree,
                            source_archive_sha256=source_sha, lock_sha256=r["lock_sha256"],
                            rawmocs_version=r["rawmocs_version"], notices=notices, distribution_authorized=False)
            require(canonical(manifest) == canonical(expected), "notice manifest/source mismatch")
            require(set(inner.namelist()) == set(notices) | {"manifest.json"}
                    and all(hash_member(inner, n) == h for n,h in notices.items()), "notice payload bytes mismatch")
    wheels = {}
    for os in PLATFORMS:
        row = selected("all-builds-dist-wheels-" + os)
        link = selected("quprs-wheel-linkage-" + os)
        wheel = asset(row)
        require((link["job_id"], link["producer_attempt"]) == (row["job_id"], row["producer_attempt"])
                and row["producer_attempt"] >= notice["producer_attempt"], "wheel linkage producer mismatch")
        with archive(row) as z:
            require(hash_member(z, wheel["name"]) == wheel["sha256"], "wheel bytes mismatch")
            with z.open(wheel["name"]) as stream, open_zip(stream) as inner:
                native = native_hashes(inner)
                paths = [n for n in inner.namelist() if n.endswith(".dist-info/quprs-registry-source.json")]
                require(len(paths) == 1, "wheel registry provenance inventory")
                provenance = json_member(inner, paths[0])
                prefix = paths[0].removesuffix("quprs-registry-source.json") + "licenses/"
                require(provenance["tree"] == tree and provenance["source_archive_sha256"] == source_sha
                        and provenance["notice_payload_sha256"] == notice_sha and provenance["rawmocs_version"] == r["rawmocs_version"]
                        and digest(provenance["original_wheel_sha256"]), "wheel registry provenance mismatch")
                embedded = {n.removeprefix(prefix):hash_member(inner,n) for n in inner.namelist() if n.startswith(prefix + "third-party/registry/")}
                require(embedded == notices, "wheel embedded notices mismatch")
        with archive(link) as z:
            require(set(z.namelist()) == {"native-linkage.json", "registry-notice-receipt.json"}, "linkage ZIP inventory")
            repack = json_member(z, "registry-notice-receipt.json")
            expected = dict(schema=1, status="REGISTRY_NOTICE_REPACK_PASS", tree=tree, wheel=wheel["name"],
                            original_sha256=provenance["original_wheel_sha256"], sha256=wheel["sha256"],
                            source_archive_sha256=source_sha, notice_payload_sha256=notice_sha,
                            registry_notices=len(notices), native_members=native, distribution_authorized=False)
            require(canonical(repack) == canonical(expected), "registry repack receipt mismatch")
            linkage = json_member(z, "native-linkage.json")
            require(type(linkage["schema"]) is int and linkage["schema"] == 1 and linkage["status"] == "LINKAGE_INVENTORY_ONLY"
                    and len(linkage["wheels"]) == 1, "linkage receipt identity")
            w = linkage["wheels"][0]; members = w["native"]
            require(w["wheel"] == wheel["name"] and w["sha256"] == wheel["sha256"]
                    and len(members) == len(native) and {m["member"]:m["sha256"] for m in members} == native
                    and all(m["format"].strip() and m["dynamic_linkage"].strip() for m in members), "native linkage inventory mismatch")
        wheels[os] = dict(wheel=wheel["name"], sha256=wheel["sha256"], native=native, linkage_artifact_id=link["id"])
    crate = selected("quprs-crate-admission")
    with archive(crate) as z:
        cr = json_member(z, "crate-admission.json")
        version = cr["version"]
        require(isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version)
                and sdist["name"] == f"quprs-{version}.tar.gz", "stable crate/sdist version mismatch")
        name = f"quprs-{version}.crate"
        require(set(z.namelist()) == {name, "crate-admission.json"} and cr["status"] == "CRATE_ADMISSION_PASS"
                and cr["tree"] == tree and cr["revision"] == revision and re.fullmatch(r"\d+\.\d+\.\d+", cr["rust_toolchain"])
                and z.getinfo(name).file_size > 0 and hash_member(z, name) == cr["sha256"], "crate receipt mismatch")
    return dict(schema=1, status="NATIVE_CHAIN_VERIFIED_ONLY", matrix_sha256=sha(canonical(matrix)),
                acquisition_sha256=matrix["acquisition_sha256"], revision=revision, tree=tree,
                source=dict(artifact_id=source["id"], sha256=source_sha, lock_sha256=r["lock_sha256"]),
                notice=dict(artifact_id=notice["id"], sha256=notice_sha, count=len(notices)), wheels=wheels,
                crate=dict(artifact_id=crate["id"], name=name, sha256=cr["sha256"], rust_toolchain=cr["rust_toolchain"]),
                distribution_authorized=False, publication_authorized=False)
