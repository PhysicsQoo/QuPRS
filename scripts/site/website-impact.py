#!/usr/bin/env python3
"""Classify an exact Git diff for Website CI. No GitHub API or third-party action."""
from __future__ import annotations

import argparse
import json
import subprocess

ROUTES = ("homepage", "browser", "docs_fast", "docs_version", "docs_reference")
ALL_GATE = {
    ".github/workflows/website-ci.yml",
    ".github/workflows/website-deploy.yml",
    ".github/workflows/website-publish.yml",
    "scripts/site/website-impact.py",
    "scripts/site/test_website_impact.py",
}
HOMEPAGE_WORKFLOW = ".github/workflows/site-homepage.yml"
BROWSER_WORKFLOW = ".github/workflows/browser-workbench.yml"
DOC_VERSION_WORKFLOW = ".github/workflows/docs-versioning-poc.yml"
DOC_REFERENCE_WORKFLOW = ".github/workflows/rust-api-docs.yml"
DOC_FAST_WORKFLOW = ".github/workflows/docs-check.yml"
DOC_FAST_FILES = {
    "scripts/check_generated_stub.py",
    "test/test_generated_stub_parity.py",
    "scripts/check_docs_examples.py",
    "scripts/check_docs_scoped_contract.py",
    "src/QuPRS/utils/solver_adapter.py",
    "src/QuPRS/utils/wmc_problem.py",
    ".github/scripts/test-docs-workflow-coverage.cjs",
    DOC_FAST_WORKFLOW,
}

DOC_REFERENCE_FILES = {
    "src/QuPRS/__init__.py",
    "src/QuPRS/interface/load_qiskit.py",
    "src/QuPRS/pathsum/core.py",
    "src/QuPRS/pathsum/core.pyi",
    "src/QuPRS/pathsum/__init__.py",
    "src/QuPRS/pathsum/statistics.py",
    "src/QuPRS/py.typed",
    "rust/Cargo.lock", "mkdocs.yml",
    "scripts/check_rust_api_docs.py",
    "scripts/stage_rust_crate_candidate.py",
    "scripts/check_docs_gate_stubs.py",
    "scripts/generate_stubs.py",
    "scripts/check_docs_site.py",
    "scripts/check_docs_science.py",
    "scripts/check_docs_visual.py",
    "scripts/check_docs_links.py",
    "scripts/docs_versioning.py",
    "scripts/rustdoc_version_selector.js",
    "scripts/build-rustdoc.sh",
    "scripts/rustdoc_quprs_head.html",
    "scripts/rustdoc_navigation.css",
    "test/test_docs_rustdoc_versions.py",
    "docs/requirements-site.txt",
    "docs/requirements-versioned.txt",
    DOC_REFERENCE_WORKFLOW,
}
DOC_VERSION_FILES = {
    "scripts/docs_versioning.py",
    "scripts/check_docs_version_browser.py",
    "scripts/check_docs_links.py",
    "scripts/rustdoc_version_selector.js",
    "scripts/build-rustdoc.sh",
    "scripts/rustdoc_quprs_head.html",
    "scripts/rustdoc_navigation.css",
    "test/test_docs_rustdoc_versions.py",
    "docs/requirements-versioned.txt",
    "docs/requirements-site.txt",
    "test/test_docs_auto_publication.py",
    "mkdocs.yml",
    ".github/workflows/docs-release-publish.yml",
    DOC_VERSION_WORKFLOW,
}

# Exact names only: these do not contribute bytes to dev site products or
# their publishers. PR validation continues to use the unfiltered routes.
# Shared publisher/policy, router, workflow and product changes stay fail-closed.
DEV_VALIDATION_ONLY = {
    "scripts/site/test_homepage.py",
    "scripts/web/test-publish-owned-paths.py",
    "scripts/web/test-pages-deployment-status.py",
    "scripts/web/test-reviewed-docs-artifact.py",
    "scripts/web/test-stable-pages-rollback.py",
    "test/test_docs_auto_publication.py",
    "test/test_docs_rustdoc_versions.py",
    "scripts/web/publish-stable-pages.sh",
    "scripts/web/reviewed_docs_artifact.py",
    ".github/workflows/docs-release-publish.yml",
}


def classify(paths: list[str]) -> dict[str, bool]:
    result = {key: False for key in ROUTES}
    if not paths:
        raise ValueError("No changed files; cannot establish website CI scope")
    for path in paths:
        if (not path or path.startswith("/") or "\\" in path or
                any(segment in {".", ".."} for segment in path.split("/"))):
            raise ValueError(f"Unsafe changed path: {path!r}")
        if path in ALL_GATE:
            return {key: True for key in ROUTES}
        if path == HOMEPAGE_WORKFLOW or path.startswith(("website/", "scripts/site/")):
            result["homepage"] = True
        if path in {BROWSER_WORKFLOW, "scripts/install_linux_deps.sh"} or path.startswith(("rust/", "web/", "scripts/web/")):
            result["browser"] = True
        if (path == DOC_REFERENCE_WORKFLOW or path in DOC_REFERENCE_FILES or
                path.startswith(("docs/site/", "rust/quprs/", "src/QuPRS/pathsum/gates/"))):
            result["docs_reference"] = True
        if path in DOC_FAST_FILES:
            result["docs_fast"] = True
        if path in DOC_VERSION_FILES or path.startswith("docs/site/"):
            result["docs_version"] = True
        # Shared publication boundary changes must exercise sibling isolation.
        if path in {
            "scripts/site/stage-homepage.py",
            "scripts/web/stage-pages.py",
            "scripts/web/publish_owned_paths.py",
            "scripts/web/test-publish-owned-paths.py",
            "scripts/web/publish-stable-pages.sh",
            "scripts/web/pages-deployment-status.py",
            "scripts/web/test-pages-deployment-status.py",
            "scripts/web/reviewed_docs_artifact.py",
            "scripts/web/test-reviewed-docs-artifact.py",
            "scripts/web/test-stable-pages-rollback.py",
            "scripts/web/verify_public_browser_assets.py",
            ".github/workflows/docs-release-publish.yml",
        }:
            result["homepage"] = True
            result["browser"] = True
            result["docs_version"] = True
        # The existing Rustdoc workflow also owns the PR preview publisher.
        if path == DOC_REFERENCE_WORKFLOW:
            result["docs_version"] = True
    return result


def classify_dev(paths: list[str]) -> dict[str, bool]:
    # Validate the full input before filtering, including unsafe paths that
    # happen to follow an ALL_GATE path (classify returns early for that case).
    for path in paths:
        classify([path])
    if not paths:
        raise ValueError("No changed files; cannot establish dev publication scope")
    relevant = [path for path in paths if path not in DEV_VALIDATION_ONLY]
    return classify(relevant) if relevant else dict.fromkeys(ROUTES, False)


def git_changed(base: str, head: str) -> list[str]:
    for sha in (base, head):
        if len(sha) != 40 or any(c not in "0123456789abcdefABCDEF" for c in sha):
            raise ValueError("Expected full commit SHAs for the PR base and head")
    merge_base = subprocess.check_output(
        ["git", "merge-base", base, head], text=True
    ).strip()
    data = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", merge_base, head])
    return sorted(p.decode("utf-8") for p in data.split(b"\0") if p)



DEV_LANES = {
    "homepage": "index.html",
    "browser": "playground/dev/source-sha.txt",
    "docs_reference": "docs/dev/source-sha.txt",
}


def revision_marker(lane, text):
    import re
    if lane == "homepage":
        markers = re.findall(r'<meta\s+name="quprs-source-revision"\s+content="([0-9a-f]{40})"\s*/?>', text)
        if len(markers) != 1:
            raise ValueError("Invalid homepage source marker")
        return markers[0]
    value = text.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("Invalid source marker: " + lane)
    return value


def checkpoint_routes(head, latest, markers, changed, ancestor, public_marker, classify):
    """Select each lane against its published source, not the last push."""
    result = dict.fromkeys(DEV_LANES, False)
    if head != latest:
        return result, {lane: "SUPERSEDED" for lane in DEV_LANES}
    if set(markers) != set(DEV_LANES):
        raise ValueError("Incomplete Pages checkpoint inventory")
    reasons = {}
    for lane in DEV_LANES:
        base = markers[lane]
        if base is None:
            result[lane], reasons[lane] = True, "MISSING_CHECKPOINT"
            continue
        if not ancestor(base, head):
            raise ValueError("Published checkpoint is not an ancestor: " + lane)
        paths = changed(base, head)
        if paths and classify(paths)[lane]:
            result[lane], reasons[lane] = True, "UNPUBLISHED_INPUT_CHANGE"
        elif public_marker(lane) != base:
            result[lane], reasons[lane] = True, "PUBLIC_READBACK_DIVERGED"
        else:
            reasons[lane] = "UP_TO_DATE"
    return result, reasons


def reconcile_dev_pages(head, pages, latest):
    """Read GitHub Pages branch provenance and the public source markers."""
    import re
    import time
    import urllib.error
    import urllib.request
    for value in (head, pages, latest):
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise ValueError("Expected full checkpoint commit SHA")
    if head != latest:
        return dict.fromkeys(DEV_LANES, False), {lane: "SUPERSEDED" for lane in DEV_LANES}
    markers = {}
    for lane, path in DEV_LANES.items():
        found = subprocess.check_output(["git", "ls-tree", "--name-only", pages, "--", path], text=True).strip()
        markers[lane] = revision_marker(lane, subprocess.check_output(["git", "show", f"{pages}:{path}"], text=True)) if found else None

    def ancestor(base, tip):
        status = subprocess.run(["git", "merge-base", "--is-ancestor", base, tip], check=False).returncode
        if status not in (0, 1):
            raise ValueError("Cannot establish Pages source ancestry")
        return status == 0

    def public_marker(lane):
        url = "https://physicsqoo.github.io/QuPRS/" + DEV_LANES[lane] + "?verify=" + head
        for attempt in range(2):
            try:
                request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
                with urllib.request.urlopen(request, timeout=10) as response:
                    if response.status != 200 or not response.geturl().startswith("https://physicsqoo.github.io/QuPRS/"):
                        raise ValueError("Unexpected Pages public origin")
                    data = response.read(1024 * 1024 + 1)
                    if len(data) > 1024 * 1024:
                        raise ValueError("Pages marker exceeds bound")
                    return revision_marker(lane, data.decode("utf-8"))
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return None
                if attempt == 1 or error.code not in (408, 429, 500, 502, 503, 504):
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == 1:
                    raise
            time.sleep(1)
        raise ValueError("Public Pages checkpoint unavailable")

    return checkpoint_routes(head, latest, markers, git_changed, ancestor, public_marker, classify_dev)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base")
    p.add_argument("--published-pages")
    p.add_argument("--latest-dev")
    p.add_argument("--head", required=True)
    p.add_argument("--github-output", required=True)
    p.add_argument("--dev-publication", action="store_true")
    a = p.parse_args()
    if a.published_pages or a.latest_dev:
        if not a.dev_publication or a.base or not a.published_pages or not a.latest_dev:
            p.error("Published checkpoints require dev mode and both commit pins")
        result, reasons = reconcile_dev_pages(a.head, a.published_pages, a.latest_dev)
        paths = []
        print(json.dumps({"checkpoint_reasons": reasons}, sort_keys=True))
    else:
        if not a.base:
            p.error("PR routing requires --base")
        paths = git_changed(a.base, a.head)
        result = classify_dev(paths) if a.dev_publication else classify(paths)
    with open(a.github_output, "a", encoding="utf-8") as output:
        for key, value in result.items():
            output.write(f"{key}={'true' if value else 'false'}\n")
    print(json.dumps({"paths": paths, "routes": result,
                      "mode": "dev-publication" if a.dev_publication else "pr-validation",
                      "validation_only_excluded": sorted(set(paths) & DEV_VALIDATION_ONLY)
                      if a.dev_publication else []}, indent=2))


if __name__ == "__main__":
    main()
