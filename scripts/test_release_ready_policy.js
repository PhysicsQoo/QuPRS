#!/usr/bin/env node
"use strict";
// Execute the actual actions/github-script release gate against synthetic job
// matrices and PR provenance. Tests are independent of a live GitHub API.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const lines = fs.readFileSync(".github/workflows/release-ready-main.yml", "utf8").split(/\r?\n/);
const start = lines.findIndex(line => line.trim() === "script: |");
assert(start >= 0, "Missing gate policy script");
const body = [];
for (let i = start + 1; i < lines.length; i += 1) {
  const line = lines[i];
  if (line.startsWith("            ")) body.push(line.slice(12));
  else if (line.trim() === "") body.push("");
  else break;
}
assert(body.length > 20, "Gate script unexpectedly small");
const evaluate = new AsyncFunction("github", "context", "core", "process", body.join("\n"));
const job = name => ({ name, status: "completed", conclusion: "success" });
const platforms = ["ubuntu-latest", "ubuntu-24.04-arm", "macos-15-intel", "macos-15"];
const versions = ["3.11", "3.12", "3.13", "3.14"];
const prefix = os => "Installed artifacts / Platform wheels ("+os+") / ";
const matrix = () => [
  ...Array.from({length:16}, (_,i) => job("Source correctness / build ("+i+")")),
  job("Installed artifacts / Verify version and release ref"),
  ...platforms.map(os => job(prefix(os)+"Build wheels on "+os)),
  job("Installed artifacts / Build source distribution"),
  ...platforms.flatMap(os => versions.map(py => job(prefix(os)+"Wheel smoke ("+os+", py"+py+")"))),
  ...Array.from({length:2}, (_,i) => job("Installed artifacts / Sdist smoke ("+i+")")),
];
async function simulate(scenario) {
  const failures = [], infos = [];
  const items = scenario.jobs || matrix();
  const context = {
    eventName: "pull_request", repo: {owner:"PhysicsQoo", repo:"QuPRS"}, runId:123,
    payload: {pull_request: {
      base: {ref:scenario.target||"main"},
      head: {ref:scenario.source||"dev",
        repo: {full_name:scenario.fullName||"PhysicsQoo/QuPRS"}}
    }}
  };
  const core = {setFailed:msg=>failures.push(msg), info:msg=>infos.push(msg)};
  const github = {paginate:async()=>items, rest:{actions:{listJobsForWorkflowRun:()=>{}}}};
  const processMock = {env:{
    SOURCE_RESULT:scenario.sourceResult||"success",
    ARTIFACT_RESULT:scenario.artifactResult||"success",
    PARITY_RESULT:scenario.parityResult||"success",
    NEGATIVE_RESULT:scenario.negativeResult||"success",
  }};
  await evaluate(github,context,core,processMock);
  return failures;
}
async function main() {
  const base = matrix();
  const cases = [
    ["valid dev-to-main promotion",{},false],
    ["valid feature-to-dev integration",{target:"dev",source:"feat/feature"},false],
    ["reject feature-to-main",{source:"feat/unreviewed"},true],
    ["reject forked dev-to-main",{fullName:"DifferentOrg/QuPRS"},true],
    ["reject missing source shard",{jobs:base.filter(x=>x.name!=="Source correctness / build (4)")},true],
    ["reject missing wheel smoke",{jobs:base.filter(x=>x.name!==prefix("macos-15-intel")+"Wheel smoke (macos-15-intel, py3.11)")},true],
    ["reject skipped sdist smoke",{jobs:base.map(x=>x.name==="Installed artifacts / Sdist smoke (1)"?{...x,conclusion:"skipped"}:x)},true],
    ["reject incomplete job",{jobs:base.map(x=>x.name===prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.12)"?{...x,status:"in_progress",conclusion:null}:x)},true],
    ["reject failure in a smoke job",{jobs:base.map(x=>x.name===prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.12)"?{...x,conclusion:"failure"}:x)},true],
    ["reject duplicated smoke masking a missing OS/Python pair",{jobs:base.map(x=>x.name===prefix("macos-15")+"Wheel smoke (macos-15, py3.13)"?{...x,name:prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.13)"}:x)},true],
    ["reject cancelled source matrix",{sourceResult:"cancelled"},true],
    ["reject missing installed matrix",{artifactResult:"skipped"},true],
    ["reject builder/publisher drift",{parityResult:"failure"},true],
    ["reject missing policy negative tests",{negativeResult:"skipped"},true],
  ];
  for (const [name, scenario, shouldFail] of cases) {
    const errors = await simulate(scenario);
    assert.equal(errors.length>0,shouldFail, name+" produced "+errors.length+" error(s)");
    console.log("PASS "+name+": "+(shouldFail?"rejected":"accepted"));
  }
  console.log("Release policy 14 positive/negative scenarios passed");
}
main().catch(error=>{console.error(error);process.exitCode=1;});

// Prevent independent wheel/sdist acceptance on dev-to-main PRs.
// The reusable release-artifact-ci.yml matrix remains required from Release-Ready Main.
{
  const publish = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const release = fs.readFileSync(".github/workflows/release-ready-main.yml", "utf8");
  const prClause = publish.split(/^  pull_request:/m)[1]?.split(/^\S/m)[0] || "";
  assert.match(prClause, /\n    branches: \[dev\]/,
    "Packaging PR CI must be scoped to dev, not main release PRs");
  assert.match(publish, /\n  push:\n    tags:\n      - 'v\*'/,
    "Tagged publishing trigger must be preserved");
  assert.match(release, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/,
    "Main Release-Ready must retain full installed archive smoke matrix");
  const source = release.split(/^  source-correctness:/m)[1]?.split(/^  installed-artifacts:/m)[0] || "";
  assert.match(source, /uses: \.\/\.github\/workflows\/pytest\.yml/,
    "Release-Ready must retain its complete source correctness matrix");
  assert.doesNotMatch(source, /require_complete_benchmarks:\s*true\b/,
    "Resource-inconclusive benchmarks must not be Required science failures");
  const pytest = fs.readFileSync(".github/workflows/pytest.yml", "utf8");
  assert.match(pytest, /python scripts\/check_benchmark_evidence\.py --junit pytest-results\.xml --json benchmark-evidence\.json/,
    "The real JUnit auditor must run on every source matrix shard");
  assert.doesNotMatch(pytest, /--require-complete/,
    "Strict performance completeness remains opt-in, not release correctness");
}

 
// Seal-only dispatch must never impersonate the Required check or allocate the matrix.
{
  const release = fs.readFileSync(".github/workflows/release-ready-main.yml", "utf8");
  const job = name => release.split(new RegExp("^  "+name+":$", "m"))[1].split(/^  [a-z][a-z0-9_-]*:$/m)[0];
  const full = "if: ${{ github.event_name != 'workflow_dispatch' || (inputs.admission_review_json == '' && inputs.admission_review_sha256 == '') }}";
  for (const name of ["source-correctness","installed-artifacts","release-parity","policy-negative-tests"]) assert.ok(job(name).includes(full));
  assert.ok(job("release-ready").includes("if: ${{ always() && (github.event_name != 'workflow_dispatch' || (inputs.admission_review_json == '' && inputs.admission_review_sha256 == '')) }}"));
  const producer = job("admission-seal");
  assert.ok(producer.includes("if: ${{ github.event_name == 'workflow_dispatch' && (inputs.admission_review_json != '' || inputs.admission_review_sha256 != '') }}"));
  assert.match(producer, /REF_PROTECTED" == true/);
  assert.match(job('release-parity'), /verify_release_checkout\.py/);
  assert.match(job('release-parity'), /quprs-release-recipe-attempt-/);
  assert.match(job('release-parity'), /include-hidden-files: true/);
  assert.match(producer, /scripts\/produce_release_seal\.py/);
  assert.match(producer, /if-no-files-found: error/);
  assert.doesNotMatch(producer, /contents: write|id-token: write|packages: write|cargo (?:build|publish)/);
}

// Platform-local smoke must not wait for unrelated wheel builders.
{
  const common = fs.readFileSync(".github/workflows/platform-wheel-ci.yml", "utf8");
  const candidate = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8");
  const publisher = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const check = text => {
    assert.match(text, /\n  artifact_install:\n[\s\S]*?    needs: build_wheels\n/);
    assert.match(text, /name: all-builds-dist-wheels-\$\{\{ inputs\.os \}\}/);
    assert.doesNotMatch(text, /pattern: all-builds-dist-wheels-\*/);
    assert.match(text, /artifact-ids: \$\{\{ needs\.build_wheels\.outputs\.wheel_artifact_id \}\}/);
    assert.match(text, /merge-multiple: true/);
    assert.match(text, /release_package_receipt\.py before/);
    assert.match(text, /release_package_receipt\.py finish/);
    assert.match(text, /CIBW_ARCHS: \$\{\{ inputs\.arch \}\}/);
    assert.match(text, /CIBW_BUILD: 'cp311-\*'/);
    assert.doesNotMatch(text, /CIBW_TEST_(?:COMMAND|EXTRAS)/,
      "The source correctness matrix owns full pytest; the builder must not repeat it");
    assert.match(text, /QUPRS_SINGLE_ABI3_WHEEL_PASS/);
    assert.match(text, /artifact-ids: \$\{\{ inputs\.notice_artifact_id \}\}/);
    assert.match(text, /NOTICE_ARTIFACT_ID" =~ \^\[1-9\]\[0-9\]\*\$/);
    assert.match(text, /if: \$\{\{ !inputs\.qualification_notice \}\}/);
    assert.match(text, /GITHUB_WORKFLOW" == "Ubuntu 26 ARM64 qualification"/);
    assert.match(text, /name: quprs-wheel-linkage-\$\{\{ inputs\.os \}\}-attempt-\$\{\{ github\.run_attempt \}\}/);
    assert.match(text, /seal_native_wheel_notices\.py repack[\s\S]*?Inventory exact candidate wheel native linkage[\s\S]*?Upload wheel artifacts/);
    assert.match(text, /--require-rawmocs-native/);
    assert.match(text, /RAWMOCS_RELEASE_WHEEL_CONSUMER_PASS/);
    assert.match(text, /python-version: \["3\.11", "3\.12", "3\.13", "3\.14"\]/);
  };
  check(common);
  assert.match(publisher, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/);
  assert.doesNotMatch(publisher, /uses: \.\/\.github\/workflows\/platform-wheel-ci\.yml/);
  for (const text of [candidate]) {
    assert.match(text, /uses: \.\/\.github\/workflows\/platform-wheel-ci\.yml/);
    assert.match(text, /platform_wheels:\n[\s\S]*?needs: \[verify_release_ref, build_sdist\]/);
    assert.match(text, /seal_native_wheel_notices\.py prepare/);
    assert.match(text, /notice_artifact_id: \$\{\{ needs\.build_sdist\.outputs\.notice_artifact_id \}\}/);
    assert.match(text, /notice_artifact_id: \$\{\{ steps\.notice_upload\.outputs\.artifact-id \}\}/);
    assert.match(text, /name: quprs-registry-notice-payload-attempt-\$\{\{ github\.run_attempt \}\}/);
    assert.doesNotMatch(text, /needs: \[verify_release_ref, build_wheels\]/);
  }
  for (const [name, mutate] of [
    ["duplicate builder test suite", x => x.replace("CIBW_BUILD: 'cp311-*'", "CIBW_BUILD: 'cp311-*'\n          CIBW_TEST_COMMAND: pytest")],
    ["lost single ABI3 build", x => x.replace("CIBW_BUILD: 'cp311-*'", "CIBW_BUILD: 'cp3*'")],
    ["lost local build dependency", x => x.replace("needs: build_wheels", "needs: build_sdist")],
    ["missing immutable wheel ID", x => x.replace("artifact-ids: ${{ needs.build_wheels.outputs.wheel_artifact_id }}", "name: untrusted-wheel")],
    ["missing immutable notice ID", x => x.replace("artifact-ids: ${{ inputs.notice_artifact_id }}", "name: untrusted-notices")],
    ["notice fallback outside qualification", x => x.replace('GITHUB_WORKFLOW" == "Ubuntu 26 ARM64 qualification"', 'GITHUB_WORKFLOW" != "Ubuntu 26 ARM64 qualification"')],
    ["cross-platform wheel download", x => x.replace("name: all-builds-dist-wheels-${{ inputs.os }}", "pattern: all-builds-dist-wheels-*")],
  ]) {
    const changed = mutate(common);
    assert.notEqual(changed, common, name);
    assert.throws(() => check(changed), undefined, name);
  }
}
// Dual-registry releases must fail closed before their first irreversible
// upload. GitHub Release is public only after both registries publish, and
// must carry the same Rust crate bytes as crates.io.
{
  const publishYaml = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const getJob = (yaml, name) => {
    const sections = yaml.split(new RegExp("^  " + name + ":\\s*$", "m"));
    assert.equal(sections.length, 2, "Expected one release job: " + name);
    return sections[1].split(/^  [a-z][a-z0-9_]*:\s*$/m)[0];
  };
  const candidateYaml = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8");
  function checkDualReleasePolicy(yaml, candidate = candidateYaml) {
    const preflight = getJob(yaml, "rust_preflight");
    const python = getJob(yaml, "publish");
    const rust = getJob(yaml, "publish_crates_io");
    const release = getJob(yaml, "github_release");
    assert.match(yaml, /format\('release-\{0\}', inputs\.recover_tag\)/,
      "Recovery of an immutable tag must share the normal tag publishing lock");
    assert.match(yaml, /format\('release-\{0\}', github\.ref_name\)/,
      "Normal tag publication must share the recovery publishing lock");
    const tagOnly = block => {
      assert.match(block, /github\.event_name == 'push'/);
      assert.match(block, /github\.ref_type == 'tag'/);
      assert.match(block, /startsWith\(github\.ref, 'refs\/tags\/v'\)/);
    };
    for (const block of [preflight, python, rust, release]) tagOnly(block);

    assert.match(preflight, /needs: verify_release_ref/);
    assert.match(preflight, /environment: crates-io/);
    assert.doesNotMatch(preflight, /id-token: write/, "Preflight must not request publishing credentials");
    assert.match(preflight, /CRATES_IO_PUBLISH_ENABLED: \$\{\{ vars\.QUPRS_CRATES_IO_PUBLISH_ENABLED \}\}/);
    assert.match(preflight, /CRATES_IO_PUBLISH_ENABLED" != "true"/);
    assert.match(preflight, /run: python3 scripts\/prepare_admitted_release\.py "\$RUNNER_TEMP\/admitted"/);
    assert.doesNotMatch(preflight, /cargo (?:package|publish)|maturin|cibuildwheel/);
    const gate = getJob(yaml, "verify_release_ref");
    assert.match(gate, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/);
    assert.match(gate, /!inputs\.recover_tag/);
    assert.doesNotMatch(gate, /(?:runs-on|steps|secrets):/);
    for (const name of ["platform_wheels", "build_sdist", "sdist_install"]) {
      assert.doesNotMatch(yaml, new RegExp("^  " + name + ":$", "m"));
      assert.match(getJob(candidate, name), /!\(github\.event_name == 'push' && github\.ref_type == 'tag'\)/);
    }
    assert.match(getJob(candidate, "verify_release_ref"), /RAWMOCS_NATIVE_DISTRIBUTION_HOLD/);
    assert.match(getJob(candidate, "verify_release_ref"), /Verify reproducible locked native crate archives without publishing\n        if: github\.event_name != 'push' \|\| github\.ref_type != 'tag'/);
    assert.match(getJob(candidate, "verify_release_ref"), /Retain the verified original crate archive\n        if: github\.event_name != 'push' \|\| github\.ref_type != 'tag'/);
    assert.match(getJob(candidate, "verify_release_ref"), /name: quprs-crate-admission/);
    assert.match(preflight, /actions\/upload-artifact@v4/);
    const uploads = preflight.split(/(?=^      - uses: actions\/upload-artifact@v4$)/m)
      .filter(block => block.startsWith("      - uses: actions/upload-artifact@v4"));
    assert.equal(uploads.length, 3, "Exactly three admitted artifact handoffs");
    for (const name of ["pypi-release-admitted", "release-native-${{ github.sha }}", "release-source-admitted"]) {
      const blocks = uploads.filter(block => block.includes("          name: " + name + "-attempt-${{ github.run_attempt }}\n"));
      assert.equal(blocks.length, 1, "Missing or duplicate admitted artifact " + name);
      assert.match(blocks[0], /^          retention-days: 90$/m, "Retention must independently cover " + name);
      assert.match(blocks[0], /^          if-no-files-found: error$/m);
    }
    assert.doesNotMatch(preflight, /crates-io-auth-action/, "OIDC token is obtained only for actual publish");
    assert.doesNotMatch(preflight, /cargo publish --manifest-path .* --registry crates-io/,
      "Native preflight must never upload to crates.io");
    assert.doesNotMatch(preflight, /action-gh-release|gh-action-pypi-publish/,
      "Preflight must never publish either registry or GitHub Release");

    assert.match(python, /needs: \[verify_release_ref, rust_preflight\]/,
      "Python publishing must depend on successful native preflight");
    assert.match(python, /id-token: write/);
    assert.match(python, /pypa\/gh-action-pypi-publish@release\/v1/);
    assert.match(python, /scripts\/reconcile_pypi_artifacts\.py plan/,
      "PyPI must compare existing files before irreversible upload");
    assert.equal((python.match(/python3 scripts\/reconcile_pypi_artifacts\.py plan/g) || []).length, 2,
      "Both original and retry upload attempts must independently reconcile immutable assets");
    assert.match(python, /scripts\/reconcile_pypi_artifacts\.py verify/,
      "PyPI must verify all registry archive hashes after upload");
    assert.match(python, /if: steps\.pypi_plan\.outputs\.publish_required == 'true'/,
      "Publishing must be skipped if all immutable files are already identical");
    assert.match(python, /packages-dir: pypi-to-upload\//,
      "Publish only the preverified missing file subset");
    assert.doesNotMatch(python, /skip-existing:\s*true/,
      "Do not silently ignore an existing mismatched PyPI distribution");

    // A failed publish action is retryable only if its upload set has
    // not changed; an attestation failure with partial uploads must not
    // silently pass as a successful registry-hash-only publication.
    assert.equal((python.match(/uses: pypa\/gh-action-pypi-publish@release\/v1/g) || []).length, 2,
      "Exactly two bounded PyPI upload attempts are permitted");
    assert.equal((python.match(/attestations: true/g) || []).length, 2,
      "Both upload actions must explicitly retain Sigstore attestations");
    assert.doesNotMatch(python, /attestations: false/,
      "Disabling Sigstore is never an acceptable retry strategy");
    assert.match(python, /id: pypi_upload_primary[\s\S]*?continue-on-error: true/,
      "A failed first attempt must be conditionally recoverable");
    assert.match(python, /if: steps\.pypi_upload_primary\.outcome == 'failure'/,
      "Never invoke the retry planner after a successful first upload");
    assert.match(python, /scripts\/reconcile_pypi_artifacts\.py plan[\s\S]*?--upload-dir pypi-to-upload-retry/,
      "The retry must recompute its immutable PyPI inventory");
    assert.match(python, /diff -u[\s\S]*?find pypi-to-upload -maxdepth 1[\s\S]*?find pypi-to-upload-retry -maxdepth 1/,
      "A partially uploaded release must block automatic retry");
    assert.match(python, /if: steps\.pypi_retry_plan\.outputs\.publish_required == 'true'/,
      "Skip retry upload if the registry already has all artifacts");
    assert.match(python, /packages-dir: pypi-to-upload-retry\//,
      "The second attempt must use only the newly verified missing artifacts");
    assert.match(python, /No successful attested PyPI publish/,
      "A failed attestation cannot be treated as success based only on artifact hashes");

    assert.doesNotMatch(python, /action-gh-release/,
      "Public GitHub Release must follow both registries");

    assert.match(rust, /needs: \[verify_release_ref, rust_preflight\]/,
      "Rust publishing must wait for the same completed artifact smoke and native preflight gates as PyPI");
    assert.doesNotMatch(rust, /needs: \[[^\]]*\bpublish\b[^\]]*\]/,
      "PyPI and crates.io must publish independently after their common safety gates");
    assert.match(rust, /environment: crates-io/);
    assert.match(rust, /id-token: write/);
    assert.match(rust, /vars\.QUPRS_CRATES_IO_PUBLISH_ENABLED == 'true'/);
    assert.match(rust, /scripts\/stage_rust_crate_candidate\.py/,
      "Rust publish must operate on isolated native crate");
    assert.match(rust, /test "\$\(git rev-parse HEAD\)" = "\$GITHUB_SHA"/,
      "Post-PyPI Rust release must verify the admitted immutable tag commit");
    assert.doesNotMatch(rust, /refs\/remotes\/origin\/main/,
      "A later main advancement must not cause a partially published release");
    assert.doesNotMatch(rust, /registry_state|api\/v1\/crates|reconcile_crates_io_publish/,
      "Normal publishing must use Cargo instead of custom registry API gates");
    assert.match(rust, /cargo package --manifest-path "\$RUNNER_TEMP\/quprs-crate\/Cargo\.toml" --locked --no-verify/);
    assert.match(rust, /sha256sum -c SHA256SUMS/,
      "The released crate must match the preflight archive");
    assert.match(rust, /rust-lang\/crates-io-auth-action@[a-f0-9]{40}/);
    assert.match(rust, /CARGO_REGISTRY_TOKEN: \$\{\{ steps\.crates_io_auth\.outputs\.token \}\}/);
    assert.match(rust, /cargo publish --manifest-path "\$RUNNER_TEMP\/quprs-crate\/Cargo\.toml" --registry crates-io --locked --no-verify/);
    assert.match(rust, /cmp "quprs-\$version\.crate"/);
    assert.match(rust, /scripts\/reconcile_crate\.py plan/);
    assert.match(rust, /scripts\/reconcile_crate\.py verify/);
    assert.match(rust, /steps\.crate_plan\.outputs\.publish_required == 'true'/);
    assert.match(release, /scripts\/reconcile_github_release\.py --directory/);
    assert.doesNotMatch(release, /--clobber|action-gh-release/);
    for (const [block, partition] of [[python,"python"],[rust,"native"],[release,"python"],[release,"native"],[release,"source"]]) {
      assert.ok(block.includes("artifact-ids: ${{ needs.rust_preflight.outputs."+partition+"_artifact_id }}"),"Missing exact handoff ID: "+partition);
      assert.ok(block.includes("scripts/prepare_admitted_release.py --verify-handoff "+partition+" "), "Missing seal handoff verification: "+partition);
      assert.doesNotMatch(block, /pattern: pypi-release-\*/);
    }
    for (const partition of ["python","native","source"]) {
      assert.ok(preflight.includes(partition+"_artifact_id: ${{ steps.admitted_"+partition+".outputs.artifact-id }}"));
    }
    assert.match(release, /needs: \[verify_release_ref, rust_preflight, publish, publish_crates_io\]/,
      "GitHub Release must wait for successful publication to both registries");

    assert.match(release, /sha256sum -c SHA256SUMS/,
      "GitHub release must attach the checked immutable crate");
    assert.match(release, /cp "\$RUNNER_TEMP\/rust-dist\/\$crate" "\$RUNNER_TEMP\/release-assets\/\$crate"/);
    assert.doesNotMatch(release, /static\.crates\.io/,
      "GitHub release must not depend on a second registry CDN request");
    assert.match(release, /SHA256SUMS.txt/);
    assert.match(release, /--directory "\$RUNNER_TEMP\/release-assets"/);
    assert.match(release, /https:\/\/pypi\.org\/project\/QuPRS\//);
    assert.match(release, /https:\/\/crates\.io\/crates\/quprs\//);
  }
  checkDualReleasePolicy(publishYaml);
  for (const jobName of ["platform_wheels", "build_sdist", "sdist_install"]) {
    const job = getJob(candidateYaml, jobName);
    const changedJob = job.replace("!(github.event_name == 'push' && github.ref_type == 'tag')", "true");
    assert.notEqual(changedJob, job, "Mutation must change candidate job: " + jobName);
    const changed = candidateYaml.replace(job, changedJob);
    assert.notEqual(changed, candidateYaml);
    assert.throws(() => checkDualReleasePolicy(publishYaml, changed), undefined,
      "Candidate permits Tag build: " + jobName);
  }
  for (const [name, mutation] of [
    ["preflight accidentally dispatched", x => x.replace(
      /(  rust_preflight:[\s\S]*?github\.event_name == )'push'/,
      "$1'workflow_dispatch'")],
    ["shorten original Rust archive retention", x => x.replace(
      /(name: release-native-\$\{\{ github\.sha \}\}-attempt-\$\{\{ github\.run_attempt \}\}[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["shorten admitted Python retention", x => x.replace(
      /(name: pypi-release-admitted[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["shorten admitted source retention", x => x.replace(
      /(name: release-source-admitted[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["preflight skips exact artifact admission", x => x.replace(
      'run: python3 scripts/prepare_admitted_release.py "$RUNNER_TEMP/admitted"', 'run: python3 scripts/unchecked.py "$RUNNER_TEMP/admitted"')],
    ["Rust publish recompiles admitted crate", x => x.replace(
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io --locked --no-verify',
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io --locked')],
    ["Rust opt-in disabled by mutation", x => x.replace(
      "vars.QUPRS_CRATES_IO_PUBLISH_ENABLED == 'true'", "true")],
    ["Python publishes before Rust preflight", x => x.replace(
      "needs: [verify_release_ref, rust_preflight]", "needs: verify_release_ref")],
    ["PyPI retry skips source artifact reconciliation", x => x.replace(
      "python3 scripts/reconcile_pypi_artifacts.py plan", "echo unchecked-artifacts")],
    ["PyPI retry ignores published archive verification", x => x.replace(
      "python3 scripts/reconcile_pypi_artifacts.py verify", "echo unchecked-registry")],
    ["PyPI retry uploads the unfiltered distribution set", x => x.replace(
      "packages-dir: pypi-to-upload/", "packages-dir: dist/")],
    ["PyPI retry disables attestations", x => x.replace(
      "attestations: true", "attestations: false")],
    ["PyPI retry does not check for partial uploads", x => x.replace(
      "diff -u \\", "echo unchecked-partial-upload")],
    ["PyPI retry may pass without an attested publisher", x => x.replace(
      "No successful attested PyPI publish", "Silently accept missing attestations")],
    ["Rust skips installed artifact safety gates", x => x.replace(
      "needs: [verify_release_ref, rust_preflight]",
      "needs: [verify_release_ref]")],
    ["Rust waits for PyPI instead of publishing independently", x => x.replace(
      "needs: [verify_release_ref, rust_preflight]",
      "needs: [verify_release_ref, rust_preflight, publish]")],
    ["Python downloads mutable artifact names", x => x.replace("artifact-ids: ${{ needs.rust_preflight.outputs.python_artifact_id }}", "pattern: pypi-release-*")],
    ["Python skips seal handoff", x => x.replace("--verify-handoff python dist", "--unchecked python dist")],
    ["Rust registry plan bypassed", x => x.replace("scripts/reconcile_crate.py plan", "scripts/unchecked.py plan")],
    ["Rust registry verification bypassed", x => x.replace("scripts/reconcile_crate.py verify", "scripts/unchecked.py verify")],
    ["GitHub Release bypasses reconciliation", x => x.replace("scripts/reconcile_github_release.py --directory", "scripts/unchecked.py --directory")],
    ["Rust package digest is not checked", x => x.replace(
      "sha256sum -c SHA256SUMS", "echo skip-checksum")],
    ["Rust publishes workspace directly", x => x.replace(
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io',
      'cargo publish --manifest-path rust/Cargo.toml --registry crates-io')],
    ["Rust rechecks mutable main after successful PyPI upload", x => x.replace(
      'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"',
      'test "$(git rev-parse HEAD)" = "$(git rev-parse refs/remotes/origin/main)"')],
    ["GitHub Release created before Rust publish", x => x.replace(
      "needs: [verify_release_ref, rust_preflight, publish, publish_crates_io]",
      "needs: [verify_release_ref, rust_preflight, publish]")],
    ["GitHub Release uses unchecked native artifact", x => x.replace(
      '(cd "$RUNNER_TEMP/rust-dist" && sha256sum -c SHA256SUMS)',
      "echo skip-archive-identity")],
    ["GitHub Release omits Rust registry link", x => x.replace(
      "https://crates.io/crates/quprs/", "https://example.invalid/crate/")],
  ]) {
    const changed = mutation(publishYaml);
    assert.notEqual(changed, publishYaml, "Mutation must change source: " + name);
    assert.throws(() => checkDualReleasePolicy(changed), undefined, name);
  }

  function checkRecoveryPolicy(yaml) {
    const ordinary = getJob(yaml, "verify_release_ref");
    const recover = getJob(yaml, "recover_crates_io");
    const gh = getJob(yaml, "recover_github_release");
    assert.match(ordinary, /!inputs\.recover_tag/,
      "Recovery must not run the full Python build/upload pipeline");
    assert.match(recover, /github\.event_name == 'workflow_dispatch'/);
    assert.match(recover, /environment: crates-io/);
    assert.match(recover, /id-token: write/);
    assert.match(recover, /SOURCE_RUN_ID: \$\{\{ inputs\.source_run_id \}\}/);
    assert.match(recover, /gh api "repos\/\$GITHUB_REPOSITORY\/actions\/runs\/\$SOURCE_RUN_ID"/);
    assert.match(recover, /git -C release-source cat-file -t/);
    assert.match(recover, /git\/tags\/\$tag_obj/);
    assert.match(recover, /sha256sum -c SHA256SUMS/);
    assert.match(recover, /cmp "\$RUNNER_TEMP\/original-crate\//);
    assert.equal((recover.match(/if: inputs\.perform_publish == true/g) || []).length, 2,
      "Recovery must gate both token acquisition and Cargo upload on explicit opt-in");
    assert.match(recover, /rust-lang\/crates-io-auth-action@[a-f0-9]{40}/);
    assert.match(recover, /cargo publish --manifest-path "\$RUNNER_TEMP\/quprs-crate\/Cargo\.toml" --registry crates-io --locked/);
    assert.doesNotMatch(recover, /gh-action-pypi-publish/);
    assert.match(gh, /needs: recover_crates_io/);
    assert.match(gh, /inputs\.perform_publish == true/);
    assert.match(gh, /reconcile_pypi_artifacts\.py verify/);
    assert.match(gh, /scripts\/release_version\.py --kind python/,
      "Recovery must publish versioned Python release links");
    assert.match(gh, /https:\/\/pypi\.org\/project\/QuPRS\/\$\{\{ steps\.prepare\.outputs\.python_version \}\}/,
      "Recovery release notes must link the exact Python version");
    assert.match(gh, /\[Changelog\]/,
      "Recovered GitHub Release must preserve the public changelog link");
    assert.match(gh, /softprops\/action-gh-release@v2/);
  }
  checkRecoveryPolicy(publishYaml);
  for (const [name, replacement] of [
    ["missing signed tag verification", ["git/tags/$tag_obj", "missing-tag-verification"]],
    ["missing crate identity comparison", ['cmp "$RUNNER_TEMP/original-crate/', 'true # "$RUNNER_TEMP/original-crate/']],
    ["missing explicit publish opt-in", ["if: inputs.perform_publish == true", "if: true"]],
    ["recovery release notes omit exact Python version", ['echo "python_version=$(cd release-source && python3 scripts/release_version.py --kind python)" >> "$GITHUB_OUTPUT"', "echo missing-version"]],
  ]) {
    const [needle, substitute] = replacement;
    const changed = publishYaml.replace(needle, substitute);
    assert.notEqual(changed, publishYaml, name + " did not mutate policy");
    assert.throws(() => checkRecoveryPolicy(changed), undefined, name);
  }
  console.log("Dual-registry publication and minimal recovery policy controls passed");
}


// The root README is version-neutral: release history belongs in CHANGELOG.
{
  const readme = fs.readFileSync("README.md", "utf8");
  const check = source => {
    assert.doesNotMatch(source, /\bv\d+\.\d+\.\d+\b/,
      "Root README must not pin a QuPRS release version");
    assert.doesNotMatch(source, /\bGanak \d+\.\d+\.\d+\b/,
      "Pinned solver versions belong in manifests or reference documents");
    assert.match(source, /https:\/\/github\.com\/PhysicsQoo\/QuPRS\/releases\/latest/,
      "README must point at the latest published release");
    assert.match(source, /https:\/\/pypi\.org\/project\/QuPRS\//,
      "README must point at current PyPI metadata");
    assert.match(source, /\(CHANGELOG\.md\)/,
      "README must route historical version details to CHANGELOG");
  };
  check(readme);
  for (const [name, mutation] of [
    ["hardcoded QuPRS version", readme + "\nFor v0.99.0 only\n"],
    ["pinned solver version", readme + "\nGanak 2.8.0 example\n"],
    ["missing latest release link", readme.replace(
      "https://github.com/PhysicsQoo/QuPRS/releases/latest",
      "https://github.com/PhysicsQoo/QuPRS/releases"
    )],
  ]) {
    assert.throws(() => check(mutation), undefined, name);
  }
  console.log("Evergreen root README and three negative controls passed");
}


// A bounded workflow inventory prevents new standalone Actions from being
// accumulated without an explicit release-policy review. Prefer reusing a
// workflow_call, scoped job, or manual script before raising this ceiling.
// Historical scientific scripts and records are NOT removed by this policy.
{
  const definitions = fs.readdirSync(".github/workflows")
    .filter(name => /\.ya?ml$/.test(name))
    .sort();
  const workflowBudget = 35; // ratcheted after historical wrapper retirement
  const checkBudget = entries => assert.ok(entries.length <= workflowBudget,
    "Workflow inventory exceeds 35; consolidate or explicitly review budget");
  checkBudget(definitions);
  assert.ok(!definitions.includes("python-reduction-profile-paired.yml"),
    "Retired Python-only profiling must not return as a standalone Action");
  assert.ok(fs.existsSync(".diagnostics/python_reduction/paired_profile.py"),
    "Retain the original source-pinned manual research reproduction script");
  // After workflow consolidation the inventory may be below its ceiling.
  // Exercise a genuinely over-budget fixture rather than assuming that one
  // additional entry must already exceed the approved maximum.
  const overBudget = Array.from(
    { length: Math.max(1, workflowBudget - definitions.length + 1) },
    (_, index) => `unreviewed-extra-${index}.yml`,
  );
  assert.throws(() => checkBudget([...definitions, ...overBudget]),
    undefined, "Over-budget workflows require an explicit budget review");
  console.log("Workflow inventory limit and retained research source PASS");
}

// A policy-only dev PR must not fire the full wheel/sdist publication matrix.
// Existing Dev Fast owns the lightweight policy test, while Release-Ready Main
// independently rechecks it during every dev -> main promotion.
{
  const publish = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const fast = fs.readFileSync(".github/workflows/dev-fast.yml", "utf8");
  const verifyRouting = (pub, dev) => {
    const pr = pub.split(/^  pull_request:/m)[1]?.split(/^\S/m)[0] || "";
    assert.doesNotMatch(pr, /^      - 'scripts\/test_release_ready_policy\.js'$/m,
      "Policy-only edits must not schedule the complete package build matrix");
    assert.match(dev, /^      - 'scripts\/test_release_ready_policy\.js'$/m,
      "Dev Fast must be triggered for a policy-only PR");
    assert.match(dev, /^        run: node scripts\/test_release_ready_policy\.js$/m,
      "Dev Fast must execute the policy negative suite");
    assert.match(pub, /^      - '\.github\/workflows\/python-publish\.yml'$/m,
      "Packaging workflow edits must retain full artifact preflight");
    assert.match(pub, /^  push:\n    tags:\n      - 'v\*'$/m,
      "Signed-tag publication remains unchanged");
  };
  verifyRouting(publish, fast);
  assert.throws(() => verifyRouting(
    publish.replace("      - '.github/workflows/python-publish.yml'\n",
      "      - '.github/workflows/python-publish.yml'\n      - 'scripts/test_release_ready_policy.js'\n"),
    fast), undefined, "Duplicate full package matrix on policy-only change");
  assert.throws(() => verifyRouting(publish,
    fast.replace("      - 'scripts/test_release_ready_policy.js'\n", "")),
    undefined, "Policy-only PR must still trigger a real check");
  assert.throws(() => verifyRouting(publish,
    fast.replace("run: node scripts/test_release_ready_policy.js", "run: echo skipped")),
    undefined, "Policy test must never be replaced with a no-op");
  console.log("Release policy-only PR routing budget and negative controls PASS");
}


// Retirement and surviving coverage: a historical source-paired cost harness
// is not an evergreen CLI supervisor safety gate. Hosted cohort recipes
// share one manual owner while preserving native eligibility.
{
  for (const path of [".github/workflows/qoo156-cli-hosted-abba.yml",".github/workflows/qoo156-cli-macro-pr-admission.yml",".github/workflows/hosted-solver-expanded-cohort.yml","scripts/qoo156_cli_abba.py","scripts/test_qoo156_verdict_guard.py","benchmarks/codspeed/test_qoo156_cli_supervisor.py","benchmarks/qoo156/single_h.qasm"]) {
    assert.ok(!fs.existsSync(path), 'retired historical harness returned: '+path);
  }
  const cli=fs.readFileSync('rust/cli/tests/supervisor.rs','utf8');
  for (const name of [
    'failed_worker_cannot_emit_a_partial_success_verdict',
    'supervisor_timeout_includes_qasm_read_and_both_cli_modes',
    'deadline_cancels_detached_process_group_helper_without_partial_verdict',
    'inherited_output_pipe_cannot_bypass_request_deadline_or_publish_success'
  ]) assert.ok(cli.includes('fn '+name+'('),'missing CLI safety regression '+name);
  const hosted=fs.readFileSync('.github/workflows/hosted-solver-comparison.yml','utf8');
  assert.doesNotMatch(hosted,/^  push:|^  pull_request:/m);
  assert.match(hosted,/^  workflow_dispatch:/m);
  assert.match(hosted,/options:\n          - original\n          - expanded\n          - historical-adapter-ab/);
  assert.match(hosted,/if: inputs\.cohort == 'original' \|\| inputs\.cohort == 'expanded'/);
  assert.match(hosted,/if: inputs\.cohort == 'historical-adapter-ab'/);
  assert.ok(!fs.existsSync('.github/workflows/rust-solver-adapter-ab.yml'), 'historical adapter A/B must use the existing manual owner');
  assert.ok(fs.existsSync('scripts/measure_solver_adapter_ab.py'), 'retain historical adapter timing reproduction script');
  assert.match(hosted,/BASE_SHA: 2cda80a03686abe1de785d5741101781f12d6c4f/);
  assert.match(hosted,/for pair in "base 1" "head 1" "head 2" "base 2"/);
  assert.match(hosted,/scripts\/measure_solver_adapter_ab\.py/);
  assert.match(hosted,/name: rust-wmc-same-host-ab/);
  assert.match(hosted,/timeout-minutes: 45/);
  assert.match(hosted,/if: inputs\.cohort == 'expanded'/);
  assert.match(hosted,/--case vqe4 --case graphstate16/);
  assert.match(hosted,/--case grover4 --case qaoa7 --case qft16/);
  assert.match(hosted,/--warmups 1 --repeats 4/);
  assert.match(hosted,/--rss-limit-mib 3072 --sample-ms 50/);
  assert.match(hosted,/budget=130/);
  assert.match(hosted,/budget=120/);
  assert.match(hosted,/native-preflight\/selected-cases\.txt/);
}


// Manual research consolidation: shared entry points, not interchangeable
// scientific claims. Keep all selected measurements and offline analysis.
{
  for (const path of [".github/workflows/ffi-phase-solver-attribution.yml",".github/workflows/rust-native-stage-attribution.yml",".github/workflows/rust-elim-success-fixtures.yml",".github/workflows/rust-elim-cost-model-audit.yml"]) {
    assert.ok(!fs.existsSync(path), 'duplicate research entry point returned: '+path);
  }
  const stage=fs.readFileSync('.github/workflows/exclusive-stage-ledger-pilot.yml','utf8');
  const elim=fs.readFileSync('.github/workflows/rust-per-elim-cost-pilot.yml','utf8');
  for(const workflow of [stage,elim]) {
    assert.match(workflow,/^  workflow_dispatch:/m);
    assert.doesNotMatch(workflow,/^  (push|pull_request|schedule):/m);
    assert.doesNotMatch(workflow,/research_request:/);
  }
  assert.match(stage,/options:\n          - exclusive\n          - ffi\n          - native/);
  for(const [study,command] of [
    ['exclusive','.diagnostics/stage_ledger/run_pilot.py'],
    ['ffi','.diagnostics/ffi_boundary/profile.py'],
    ['native','.diagnostics/rust_stage_ledger/run.py']
  ]) {
    assert.ok(stage.includes("inputs.study == '"+study+"'"));
    assert.ok(stage.includes('python -u '+command));
  }
  assert.equal((stage.match(/maturin develop --release -E dev/g)||[]).length,1);
  assert.match(stage,/submodules: \$\{\{ inputs\.study == 'native' && 'false' \|\| 'recursive' \}\}/);
  assert.match(stage,/gpmc-release-source\.txt/);
  assert.match(elim,/options:\n          - six-family\n          - matched-fixtures\n          - historical-lofo/);
  assert.match(elim,/if: inputs\.study == 'six-family'/);
  assert.match(elim,/if: inputs\.study == 'matched-fixtures'/);
  assert.match(elim,/if: inputs\.study == 'historical-lofo'/);
  assert.match(elim,/controlled_elim_success_failure_cost_matrix/);
  assert.match(elim,/\.diagnostics\/elim_timing\/pilot\.py/);
  assert.match(elim,/\.diagnostics\/elim_success_fixture\/analyze\.py/);
  const offline=elim.split(/^  source-pinned-model-audit:/m)[1];
  assert.match(offline,/39528135089/);
  assert.match(offline,/\.diagnostics\/cost_model_lofo\/validate\.py/);
  assert.doesNotMatch(offline,/rust-toolchain|maturin|cargo test/);
}


// Historical research branches no longer exist. Retain the scientific
// manual entrypoints and the live cross-backend PR gate, not dead pushes.
{
  for (const name of [
    'fixed-host-solver-validation', 'wmc-interval-reference',
    'solver-cross-backend-conformance', 'paper-python-fidelity'
  ]) {
    const source = fs.readFileSync('.github/workflows/'+name+'.yml', 'utf8');
    assert.match(source, /^  workflow_dispatch:/m, 'missing research replay '+name);
    assert.doesNotMatch(source, /^  push:/m, 'retired branch trigger returned '+name);
    if (name === 'solver-cross-backend-conformance') {
      assert.match(source, /^  pull_request:\n    branches: \[dev\]/m);
    } else {
      assert.doesNotMatch(source, /^  pull_request:/m);
    }
  }
  const fixed = fs.readFileSync('.github/workflows/fixed-host-solver-validation.yml','utf8');
  assert.match(fixed, /if: inputs\.mode == 'hosted'/);
  assert.match(fixed, /inputs\.mode == 'fixed-host'/);
  const browser = fs.readFileSync('.github/workflows/browser-workbench.yml','utf8');
}


// Common Linux APT policy must remain wired to the recurring CI lanes.
{
  const deps=fs.readFileSync('scripts/install_linux_deps.sh','utf8');
  for(const marker of ['APT_ALREADY_INSTALLED','APT_DOWNLOAD_FAILED',
                        '--download-only install','--no-download install',
                        'APT::Update::Error-Mode=any','APT_INSTALL_VERIFICATION_FAILED']) {
    assert.ok(deps.includes(marker), 'missing shared APT policy '+marker);
  }
  const browser=fs.readFileSync('.github/workflows/browser-workbench.yml','utf8');
  assert.equal((browser.match(/sudo --preserve-env=GITHUB_ACTIONS,RUNNER_ENVIRONMENT sh scripts\/install_linux_deps\.sh --apt-packages libgmp-dev libmpfr-dev zlib1g-dev/g)||[]).length,2);
  // The two APT fallbacks and three capture fallbacks are separate historical routes.
  for (const [step, fallback] of [
    ["Build pinned original MPFR GPMC", 2],
    ["Native upstream unit suite in the default numerical profile", 1],
    ["Build actual QuPRS core as WebAssembly", 1],
    ["Verify exact browser toolchain evidence against tested WASM", 1],
  ]) {
    const text = browser.split("      - name: "+step+"\n")[1].split(/^      - /m)[0];
    assert.equal((text.match(/test "\$LEGACY_RELEASE_SOURCE" = true/g)||[]).length, fallback, step);
    assert.match(text, /LEGACY_RELEASE_SOURCE: \$\{\{ inputs\.release_tag != '' && inputs\.source_sha != '' \}\}/);
  }
  for(const name of ['codspeed','dev-fast','pytest']) {
    const workflow=fs.readFileSync('.github/workflows/'+name+'.yml','utf8');
    assert.match(workflow,/sudo --preserve-env=GITHUB_ACTIONS,RUNNER_ENVIRONMENT sh scripts\/install_linux_deps\.sh --apt-packages cmake libgmp-dev libmpfr-dev zlib1g-dev/);
  }
  const wheel=fs.readFileSync('.github/workflows/platform-wheel-ci.yml','utf8');
  assert.match(wheel,/sudo --preserve-env=GITHUB_ACTIONS,RUNNER_ENVIRONMENT sh scripts\/install_linux_deps\.sh --apt-packages libgmp10 libmpfr6 zlib1g/);
  const fast=fs.readFileSync('.github/workflows/dev-fast.yml','utf8');
  assert.ok(fast.includes('python3 scripts/test_install_linux_deps.py'));
}

// Historical relink delta is tested by the existing release policy owner.
require("node:child_process").execFileSync("python3", ["scripts/test_release_relink_delta.py"], {stdio:"inherit"});
