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
  job("Source correctness / Pytest push source admission"),
  ...platforms.flatMap(os => versions.map(py => job(`Source correctness / build (${py}, ${os})`))),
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
    eventName: scenario.eventName || "pull_request", ref: scenario.ref || "refs/tags/v0.18.3",
    repo: {owner:"PhysicsQoo", repo:"QuPRS"}, runId:123,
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
    SOURCE_REUSED_RUN:scenario.reused||"",
    ARTIFACT_RESULT:scenario.artifactResult||"success",
    TAG_REBUILD:scenario.tagRebuild ? "true" : "false",
  }};
  await evaluate(github,context,core,processMock);
  return failures;
}
async function main() {
  const base = matrix();
  const reusedJobs = base.filter(j=>!j.name.startsWith("Source correctness / build ("));
  const skippedParent = {...job("Source correctness / build"), conclusion:"skipped"};
  const skippedMatrix = base.map(j=>j.name.startsWith("Source correctness / build (")?{...j,conclusion:"skipped"}:j);
  const rebuildJobs = base.map(j=>({...j,name:"Rebuild missing release candidate / "+j.name}));
  const rebuild = {eventName:"push",tagRebuild:true,jobs:rebuildJobs};
  const cases = [
    ["valid signed-Tag rebuild gate",rebuild,false],
    ["reject rebuild from branch",{...rebuild,ref:"refs/heads/main"},true],
    ["reject rebuild from PR",{...rebuild,eventName:"pull_request"},true],
    ["reject rebuild with unprefixed borrowed jobs",{...rebuild,jobs:base},true],
    ["reject rebuild missing wheel smoke",{...rebuild,jobs:rebuildJobs.filter(j=>!j.name.endsWith("Wheel smoke (macos-15, py3.14)"))},true],
    ["reject rebuild with failed source gate",{...rebuild,sourceResult:"failure"},true],
    ["reject rebuild claiming PR source reuse",{...rebuild,reused:"42"},true],
    ["valid dev-to-main promotion",{},false],
    ["valid feature-to-dev integration",{target:"dev",source:"feat/feature"},false],
    ["reject feature-to-main",{source:"feat/unreviewed"},true],
    ["reject forked dev-to-main",{fullName:"DifferentOrg/QuPRS"},true],
    ["reject missing source shard",{jobs:base.filter(x=>x.name!=="Source correctness / build (3.12, ubuntu-latest)")},true],
    ["reject duplicate source shard",{jobs:base.map(x=>x.name==="Source correctness / build (3.12, ubuntu-latest)"?job("Source correctness / build (3.11, ubuntu-latest)"):x)},true],
    ["accept verified dev matrix",{jobs:reusedJobs,reused:"12345"},false],
    ["accept verified reuse with skipped parent",{jobs:[...reusedJobs,skippedParent],reused:"12345"},false],
    ["accept verified reuse with skipped matrix",{jobs:skippedMatrix,reused:"12345"},false],
    ["reject skipped parent without proof",{jobs:[...reusedJobs,skippedParent]},true],
    ["reject failed parent despite proof",{jobs:[...reusedJobs,{...skippedParent,conclusion:"failure"}],reused:"12345"},true],
    ["reject partial skipped matrix",{jobs:[...reusedJobs,{...base[1],conclusion:"skipped"}],reused:"12345"},true],
    ["reject duplicate skipped slots",{jobs:skippedMatrix.map(j=>j.name==="Source correctness / build (3.12, ubuntu-latest)"?{...j,name:"Source correctness / build (3.11, ubuntu-latest)"}:j),reused:"12345"},true],
    ["reject absent reuse proof",{jobs:reusedJobs},true],
    ["reject invalid reuse ID",{jobs:reusedJobs,reused:"invalid"},true],
    ["reject reuse with failed admission",{jobs:reusedJobs.map(x=>x.name.startsWith("Source correctness /")?{...x,conclusion:"failure"}:x),reused:"12345"},true],
    ["reject reuse with allocated source shards",{jobs:base,reused:"12345"},true],
    ["reject reuse on feature PR",{target:"dev",source:"feature",jobs:reusedJobs,reused:"12345"},true],
    ["reject missing wheel smoke",{jobs:base.filter(x=>x.name!==prefix("macos-15-intel")+"Wheel smoke (macos-15-intel, py3.11)")},true],
    ["reject skipped sdist smoke",{jobs:base.map(x=>x.name==="Installed artifacts / Sdist smoke (1)"?{...x,conclusion:"skipped"}:x)},true],
    ["reject incomplete job",{jobs:base.map(x=>x.name===prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.12)"?{...x,status:"in_progress",conclusion:null}:x)},true],
    ["reject failure in a smoke job",{jobs:base.map(x=>x.name===prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.12)"?{...x,conclusion:"failure"}:x)},true],
    ["reject duplicated smoke masking a missing OS/Python pair",{jobs:base.map(x=>x.name===prefix("macos-15")+"Wheel smoke (macos-15, py3.13)"?{...x,name:prefix("ubuntu-latest")+"Wheel smoke (ubuntu-latest, py3.13)"}:x)},true],
    ["reject cancelled source matrix",{sourceResult:"cancelled"},true],
    ["reject missing installed matrix",{artifactResult:"skipped"},true],
    ["reject failed shared package preflight",{jobs:base.map(x=>x.name==="Installed artifacts / Verify version and release ref"?{...x,conclusion:"failure"}:x)},true],
    ["reject skipped shared package preflight",{jobs:base.map(x=>x.name==="Installed artifacts / Verify version and release ref"?{...x,conclusion:"skipped"}:x)},true],
    ["reject missing shared package preflight",{jobs:base.filter(x=>x.name!=="Installed artifacts / Verify version and release ref")},true],
  ];
  for (const [name, scenario, shouldFail] of cases) {
    const errors = await simulate(scenario);
    assert.equal(errors.length>0,shouldFail, name+" produced "+errors.length+" error(s)");
    console.log("PASS "+name+": "+(shouldFail?"rejected":"accepted"));
  }
  console.log(`Release policy ${cases.length} positive/negative scenarios passed`);
}
main().catch(error=>{console.error(error);process.exitCode=1;});

// Prevent independent wheel/sdist acceptance on dev-to-main PRs.
// The reusable release-artifact-ci.yml matrix remains required from Release-Ready Main.
{
  const publish = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const release = fs.readFileSync(".github/workflows/release-ready-main.yml", "utf8");
  const artifact = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8");
  const prClause = artifact.split(/^  pull_request:/m)[1]?.split(/^\S/m)[0] || "";
  assert.doesNotMatch(publish, /^  pull_request:/m, "Publisher must not own a PR matrix");
  assert.match(prClause, /\n    branches: \[dev\]/,
    "Read-only packaging PR CI must be scoped to dev, not main release PRs");
  assert.match(publish, /\n  push:\n    tags:\n      - 'v\*'/,
    "Tagged publishing trigger must be preserved");
  assert.match(release, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/,
    "Main Release-Ready must retain full installed archive smoke matrix");
  assert.match(release, /needs: \[source-correctness, installed-artifacts\]/);
  assert.doesNotMatch(release, /^  (release-parity|policy-negative-tests):$/m);
  const preflight = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8").split(/^  platform_wheels:/m)[0];
  assert.match(preflight, /run: \|\n\s+node scripts\/test_release_ready_policy\.js\n\s+python3 scripts\/verify_release_artifact_workflow_parity\.py --self-test/,
    "Shared package preflight must execute both policy checks");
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

 
// Platform-local smoke must not wait for unrelated wheel builders.
{
  const common = fs.readFileSync(".github/workflows/platform-wheel-ci.yml", "utf8");
  const candidate = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8");
  const publisher = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const check = text => {
    assert.match(text, /\n  artifact_install:\n[\s\S]*?    needs: build_wheels\n/);
    assert.match(text, /name: all-builds-dist-wheels-\$\{\{ inputs\.os \}\}/);
    assert.doesNotMatch(text, /pattern: all-builds-dist-wheels-\*/);
    assert.match(text, /CIBW_ARCHS: \$\{\{ inputs\.arch \}\}/);
    assert.match(text, /CIBW_BUILD: 'cp311-\*'/);
    assert.doesNotMatch(text, /CIBW_TEST_(?:COMMAND|EXTRAS)/,
      "The source correctness matrix owns full pytest; the builder must not repeat it");
    assert.match(text, /QUPRS_SINGLE_ABI3_WHEEL_PASS/);
    assert.match(text, /CIBW_ENVIRONMENT_LINUX: .*QUPRS_GPMC_WHEEL_SOURCE=1 QUPRS_RECORD_WHEEL_TOOLCHAIN=1/);
    assert.match(text, /CIBW_ENVIRONMENT_MACOS=.*QUPRS_RECORD_WHEEL_TOOLCHAIN=1/);
    assert.match(text, /QuPRS\/utils\/wmc_tools\/quprs-rustc\.txt/);
    assert.match(text, /QUPRS_WHEEL_TOOLCHAIN/);
    assert.match(text, /name: quprs-registry-notice-payload/);
    assert.match(text, /seal_native_wheel_notices\.py repack[\s\S]*?Inventory exact candidate wheel native linkage[\s\S]*?Upload wheel artifacts/);
    assert.match(text, /--require-rawmocs-native/);
    assert.match(text, /RAWMOCS_RELEASE_WHEEL_CONSUMER_PASS/);
    assert.match(text, /python-version: \["3\.11", "3\.12", "3\.13", "3\.14"\]/);
  };
  check(common);
  assert.match(publisher, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/);
  assert.match(candidate, /Verify reproducible locked native crate archives without uploading/);
  assert.match(candidate, /cmp "\$RUNNER_TEMP\/quprs-package-first[\s\S]*?Retain verified native crate candidate[\s\S]*?cp "\$RUNNER_TEMP\/quprs-package-first\/target\/package\/quprs-\$version\.crate"/);
  assert.match(candidate, /"status": "CRATE_ADMISSION_PASS"/);
  assert.match(candidate, /"distribution_authorized": False, "publication_authorized": False/);
  assert.match(candidate, /name: quprs-native-crate-candidate\n\s+path: \$\{\{ runner\.temp \}\}\/quprs-native-crate-candidate\//);
  for (const text of [candidate]) {
    assert.match(text, /uses: \.\/\.github\/workflows\/platform-wheel-ci\.yml/);
    assert.match(text, /platform_wheels:\n[\s\S]*?needs: \[verify_release_ref, build_sdist\]/);
    assert.match(text, /seal_native_wheel_notices\.py prepare/);
    assert.doesNotMatch(text, /needs: \[verify_release_ref, build_wheels\]/);
  }
  for (const [name, mutate] of [
    ["duplicate builder test suite", x => x.replace("CIBW_BUILD: 'cp311-*'", "CIBW_BUILD: 'cp311-*'\n          CIBW_TEST_COMMAND: pytest")],
    ["lost single ABI3 build", x => x.replace("CIBW_BUILD: 'cp311-*'", "CIBW_BUILD: 'cp3*'")],
    ["lost local build dependency", x => x.replace("needs: build_wheels", "needs: build_sdist")],
    ["cross-platform wheel download", x => x.replace("name: all-builds-dist-wheels-${{ inputs.os }}", "pattern: all-builds-dist-wheels-*")],
  ]) {
    const changed = mutate(common);
    assert.notEqual(changed, common, name);
    assert.throws(() => check(changed), undefined, name);
  }
}
// Rerun-only replacement of stable intermediate artifacts; first attempts fail on collisions.
{
  const expected = {
  "release-artifact-ci.yml": [
    "quprs-native-crate-candidate",
    "quprs-native-rust-source-candidate",
    "quprs-registry-notice-payload",
    "all-builds-dist-sdist"
  ],
  "platform-wheel-ci.yml": [
    "quprs-wheel-linkage-${{ inputs.os }}",
    "all-builds-dist-wheels-${{ inputs.os }}"
  ],
  "browser-workbench.yml": [
    "quprs-core",
    "quprs-gpmc",
    "browser-validation",
    "tested-browser-site"
  ],
  "python-publish.yml": [
    "pypi-release-admitted",
    "release-native-${{ github.sha }}",
    "release-source-admitted"
  ]
};
  const check = (source, names, publisher = false) => {
    const lines = source.split("\n");
    for (const name of names) {
      const hits = lines.map((line,i) => line === "          name: " + name &&
        lines.slice(Math.max(i-5,0),i).some(x => x.includes("actions/upload-artifact@v4")) ? i : -1).filter(i=>i>=0);
      assert.equal(hits.length, publisher ? 2 : 1, "Missing route-specific stable-name upload: " + name);
      if (publisher) {
        const guards = hits.map(i=>lines.slice(i-5,i).filter(x=>x.includes("        if: ")).at(-1));
        assert.deepEqual(guards, ["        if: steps.candidate.outputs.reuse == 'true'",
                                  "        if: needs.verify_release_ref.outputs.reuse != 'true'"]);
      }
      for (const hit of hits) {
        const block = [];
        for(let i=hit+1; i<lines.length && /^ {10,}\S/.test(lines[i]); i++) block.push(lines[i]);
        assert.equal(block.filter(line => line === "          overwrite: ${{ github.run_attempt > 1 }}").length, 1,
          "Missing rerun-only overwrite: " + name);
      }
    }
  };
  for (const [file, names] of Object.entries(expected)) {
    const source = fs.readFileSync(".github/workflows/" + file, "utf8");
    const publisher = file === "python-publish.yml";
    check(source, names, publisher);
    assert.throws(() => check(source.replace("          overwrite: ${{ github.run_attempt > 1 }}", "          overwrite: true"), names, publisher));
    if (publisher) assert.throws(() => check(source.replace("if: steps.candidate.outputs.reuse == 'true'", "if: true"), names, true));
  }
  assert.doesNotMatch(fs.readFileSync(".github/workflows/platform-wheel-ci.yml","utf8"), /name: pypi-release-wheels-/);
  console.log("Stable artifact rerun controls PASS");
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
  function checkDualReleasePolicy(yaml) {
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

    assert.match(preflight, /needs: \[verify_release_ref, rebuild_candidate\]/);
    assert.match(preflight, /needs\.verify_release_ref\.result == 'success'/);
    assert.match(preflight, /needs\.verify_release_ref\.outputs\.rebuild == 'false' && needs\.rebuild_candidate\.result == 'skipped'/);
    assert.match(preflight, /needs\.verify_release_ref\.outputs\.rebuild == 'true' && needs\.verify_release_ref\.outputs\.reuse == 'false' && needs\.rebuild_candidate\.result == 'success'/);
    assert.match(preflight, /QUPRS_REBUILT_CANDIDATE: \$\{\{ needs\.verify_release_ref\.outputs\.rebuild \}\}/);
    const rebuild = getJob(yaml, "rebuild_candidate");
    assert.match(rebuild, /needs: verify_release_ref/);
    assert.match(rebuild, /if: needs\.verify_release_ref\.outputs\.rebuild == 'true'/);
    assert.match(rebuild, /uses: \.\/\.github\/workflows\/release-ready-main\.yml/);
    assert.match(rebuild, /tag_rebuild: true/);
    assert.doesNotMatch(rebuild, /contents: write|id-token: write/);
    assert.match(preflight, /environment: crates-io/);
    assert.doesNotMatch(preflight, /id-token: write/, "Preflight must not request publishing credentials");
    assert.match(preflight, /CRATES_IO_PUBLISH_ENABLED: \$\{\{ vars\.QUPRS_CRATES_IO_PUBLISH_ENABLED \}\}/);
    assert.match(preflight, /CRATES_IO_PUBLISH_ENABLED" != "true"/);
    assert.match(preflight, /scripts\/prepare_admitted_release\.py --stage-tag/);
    assert.match(preflight, /scripts\/prepare_admitted_release\.py --publish-staged-source/);
    assert.match(preflight, /APPROVAL_SHA256: \$\{\{ needs\.verify_release_ref\.outputs\.approval_sha256 \|\| steps\.admit\.outputs\.approval_sha256 \}\}/);
    assert.ok(preflight.lastIndexOf("actions/upload-artifact@v4") < preflight.indexOf("--publish-staged-source"),
      "Preserve admitted bytes before first source publication");
    assert.match(preflight, /contents: write/, "Only the approved source-only delivery uses this permission");
    assert.doesNotMatch(preflight, /cargo (?:package|publish)|maturin|cibuildwheel/);
    const candidate = getJob(yaml, "candidate_artifacts");
    assert.match(candidate, /github\.event_name == 'workflow_dispatch' && !inputs\.recover_tag/,
      "Only an explicit manual dry-run may invoke the package matrix from Publisher");
    assert.match(candidate, /uses: \.\/\.github\/workflows\/release-artifact-ci\.yml/);
    for (const name of ["platform_wheels", "build_sdist", "sdist_install"]) {
      assert.doesNotMatch(yaml, new RegExp("^  " + name + ":$", "m"));
    }
    const tagVerify = getJob(yaml, "verify_release_ref");
    assert.match(tagVerify, /if: \$\{\{ github\.event_name == 'push' && github\.ref_type == 'tag' \}\}/);
    assert.match(tagVerify, /RAWMOCS_NATIVE_DISTRIBUTION_HOLD/);
    // Full history checkout must explicitly select the commit, not the
    // implicit tag event ref+peeled SHA combination that rewrites a signed tag.
    for (const block of [tagVerify, preflight]) {
      assert.match(block, /uses: actions\/checkout@v4\n        with:\n(?:          #[^\n]*\n)*          ref: \$\{\{ github\.sha \}\}\n          fetch-depth: 0/);
    }
    assert.match(tagVerify, /test "\$\(git rev-parse HEAD\)" = "\$GITHUB_SHA"/);
    assert.match(tagVerify, /test "\$\(git cat-file -t "\$tag_obj"\)" = tag/);
    assert.match(tagVerify, /git\/ref\/tags\/\$GITHUB_REF_NAME/);
    assert.match(tagVerify, /git\/tags\/\$tag_obj/);
    assert.match(tagVerify, /\.object\.sha == \$head and \.verification\.verified == true/);
    assert.doesNotMatch(tagVerify, /cargo package/);
    assert.match(tagVerify, /scripts\/prepare_admitted_release\.py --plan-tag-rebuild "\$RUNNER_TEMP\/admitted"/);
    assert.doesNotMatch(tagVerify, /contents: write|id-token: write|--publish-staged-source/);
    assert.match(preflight, /actions\/upload-artifact@v4/);
    for (const owner of [tagVerify, preflight]) {
      const uploads = owner.split(/(?=^      - uses: actions\/upload-artifact@v4$)/m)
        .filter(block => block.startsWith("      - uses: actions/upload-artifact@v4"));
      assert.equal(uploads.length, 3, "Exactly three admitted artifact handoffs per exclusive route");
      for (const name of ["pypi-release-admitted", "release-native-${{ github.sha }}", "release-source-admitted"]) {
        const blocks = uploads.filter(block => block.includes("          name: " + name + "\n"));
        assert.equal(blocks.length, 1, "Missing or duplicate admitted artifact " + name);
        assert.match(blocks[0], /^          retention-days: 90$/m, "Retention must independently cover " + name);
        assert.match(blocks[0], /^          if-no-files-found: error$/m);
      }
    }
    assert.doesNotMatch(preflight, /crates-io-auth-action/, "OIDC token is obtained only for actual publish");
    assert.doesNotMatch(preflight, /cargo publish --manifest-path .* --registry crates-io/,
      "Native preflight must never upload to crates.io");
    assert.doesNotMatch(preflight, /action-gh-release|gh-action-pypi-publish/,
      "Preflight must never publish either registry or the official package GitHub Release");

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
    assert.match(rust, /static\.crates\.io/);
    assert.match(rust, /if ! cargo publish --manifest-path /,
      "Normal rerun must reconcile a possible already published crate");
    assert.match(rust, /echo "\$expected  \$RUNNER_TEMP\/published\.crate" \| sha256sum -c -/,
      "Even a failed Cargo upload must never pass without exact public bytes");
    assert.match(release, /release-source-admitted/);
    assert.match(release, /rust-dist\/stable-request\.json/);
    assert.match(release, /needs: \[verify_release_ref, rust_preflight, publish, publish_crates_io, docker_release, pages_release\]/,
      "GitHub Release must wait for every required distribution");
    for (const name of ["docker_release", "pages_release"]) {
      const lane = getJob(yaml, name);
      tagOnly(lane);
      assert.match(lane, /needs: \[verify_release_ref, rust_preflight, publish, publish_crates_io\]/);
      assert.doesNotMatch(lane, /always\(\)/);
    }
    assert.match(getJob(yaml, "docker_release"), /uses: \.\/\.github\/workflows\/docker-build\.yml/);
    assert.match(getJob(yaml, "pages_release"), /uses: \.\/\.github\/workflows\/docs-release-publish\.yml/);
    for (const name of ["verify_release_ref","rust_preflight","publish","publish_crates_io","docker_release","pages_release"])
      assert.ok(release.includes("needs." + name + ".result == 'success'"), "missing required result " + name);
    for (const name of ["docker_release.outputs.verified","pages_release.outputs.docs_verified","pages_release.outputs.browser_verified"])
      assert.ok(release.includes("needs." + name + " == 'true'"), "missing readback " + name);
    assert.match(release, /run: test "\$COMPLETE" = true/);
    assert.ok(release.indexOf('run: test "$COMPLETE" = true') < release.indexOf("--publish-github-release"));
    assert.match(release, /scripts\/prepare_admitted_release\.py --publish-github-release/);
    assert.doesNotMatch(release, /softprops\/action-gh-release|--clobber/);
    assert.match(release, /pattern: pypi-release-\*/);
    assert.match(release, /release-native-/);
    assert.match(release, /sha256sum -c SHA256SUMS/,
      "GitHub release must attach the checked immutable crate");
    assert.match(release, /cp "\$RUNNER_TEMP\/rust-dist\/\$crate" "\$RUNNER_TEMP\/release-assets\/\$crate"/);
    assert.doesNotMatch(release, /static\.crates\.io/,
      "GitHub release must not depend on a second registry CDN request");
    assert.match(release, /SHA256SUMS.txt/);
    assert.match(release, /--publish-github-release "\$RUNNER_TEMP\/release-assets"/);
    assert.match(release, /https:\/\/pypi\.org\/project\/QuPRS\//);
    assert.match(release, /https:\/\/crates\.io\/crates\/quprs\//);
  }
  checkDualReleasePolicy(publishYaml);
  // Execute the actual completion predicate and shell guard, not a separate
  // hand-written policy. No provider credentials or network required.
  {
    const release = getJob(publishYaml, "github_release");
    const predicate = release.match(/COMPLETE: \$\{\{ (.+) \}\}/)[1];
    const guard = release.match(/run: (test "\$COMPLETE" = true)/)[1];
    const complete = new Function("needs", "return (" + predicate + ")");
    const good = Object.fromEntries(["verify_release_ref","rust_preflight","publish",
      "publish_crates_io","docker_release","pages_release"].map(n => [n,{result:"success",outputs:{}}]));
    good.docker_release.outputs.verified = "true";
    Object.assign(good.pages_release.outputs,{docs_verified:"true",browser_verified:"true"});
    const admitted = needs => require("node:child_process").spawnSync("bash",["-c",guard],
      {env:{...process.env,COMPLETE:String(complete(needs))}}).status === 0;
    assert.equal(admitted(good),true);
    for (const name of Object.keys(good)) {
      for (const result of ["failure","cancelled","skipped"]) {
        const bad = structuredClone(good); bad[name].result = result;
        assert.equal(admitted(bad),false,name + " " + result);
      }
    }
    for (const [name,output] of [["docker_release","verified"],
        ["pages_release","docs_verified"],["pages_release","browser_verified"]]) {
      for (const value of [undefined,"false",""]) {
        const bad = structuredClone(good); bad[name].outputs[output] = value;
        assert.equal(admitted(bad),false,name+" "+output);
      }
    }
    // A retry of only the missing lane may finalize once all inherited
    // successful results and readbacks are present.
    const retry = structuredClone(good); retry.pages_release.outputs.browser_verified="";
    assert.equal(admitted(retry),false);
    retry.pages_release.outputs.browser_verified="true";
    assert.equal(admitted(retry),true);
    console.log("Release-last failure/skip/cancel/readback/recovery guard PASS");
  }
  // Execute the actual Buildx absence classifier from the publishing step.
  // Buildx can report "ERROR: <fully-qualified-image>: not found", not
  // necessarily "manifest unknown". Authentication and other references
  // must never be treated as a missing immutable version.
  {
    const docker = fs.readFileSync(".github/workflows/docker-build.yml", "utf8");
    const fn = docker.match(/^ {10}manifest_missing\(\) \{\n[\s\S]*?^ {10}\}/m);
    assert.ok(fn, "Missing Docker manifest absence classifier");
    const shell = fn[0].split("\n").map(line => line.slice(10)).join("\n");
    const ghcr = "ghcr.io/example/quprs:0.18.3";
    const hub = "example/quprs:0.18.3";
    for (const [ref, error, expected] of [
      [ghcr, "ERROR: " + ghcr + ": not found", true],
      [hub, "ERROR: docker.io/" + hub + ": not found", true],
      [hub, "ERROR: " + hub + ": not found", true],
      [ghcr, "ERROR: manifest unknown: manifest unknown", true],
      [ghcr, "ERROR: MANIFEST_UNKNOWN", true],
      [ghcr, "ERROR: ghcr.io/example/quprs:other: not found", false],
      [ghcr, "ERROR: unauthorized: manifest unknown", false],
      [ghcr, "ERROR: denied: requested access to the resource is denied", false],
      [ghcr, "ERROR: HTTP 429: manifest unknown", false],
      [ghcr, "ERROR: context deadline exceeded", false],
      [ghcr, "", false],
    ]) {
      const result = require("node:child_process").spawnSync("bash",
        ["-c", shell + '\nmanifest_missing "$1" "$2"', "_", ref, error]);
      assert.equal(result.status === 0, expected, error);
    }
    console.log("Docker manifest absence classification PASS");
  }
  for (const [name, mutation] of [
    ["implicit event checkout may peel annotated tag", x => x.replace(
      "          ref: ${{ github.sha }}\n          fetch-depth: 0", "          fetch-depth: 0")],
    ["fallback preflight may peel annotated tag", x => x.replace(
      /(  rust_preflight:[\s\S]*?uses: actions\/checkout@v4\n        with:\n)          ref: \$\{\{ github\.sha \}\}\n/,
      "$1")],
    ["ordinary publisher skips signed tag verification", x => x.replace(
      "git/tags/$tag_obj", "missing-tag-verification")],
    ["ordinary publisher accepts unverified signature", x => x.replace(
      ".verification.verified == true", ".verification.verified == false")],
    ["preflight accidentally dispatched", x => x.replace(
      /(  rust_preflight:[\s\S]*?github\.event_name == )'push'/,
      "$1'workflow_dispatch'")],
    ["shorten original Rust archive retention", x => x.replace(
      /(name: release-native-\$\{\{ github\.sha \}\}[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["shorten admitted Python retention", x => x.replace(
      /(name: pypi-release-admitted[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["shorten admitted source retention", x => x.replace(
      /(name: release-source-admitted[\s\S]*?retention-days: )90/, (_match, prefix) => prefix + "7")],
    ["preflight skips exact artifact admission", x => x.replace(
      "scripts/prepare_admitted_release.py --publish-staged-source", "scripts/unchecked.py --publish-staged-source")],
    ["rebuild always allocates runners", x => x.replace(
      "if: needs.verify_release_ref.outputs.rebuild == 'true'", "if: true")],
    ["failed rebuild authorizes publishing", x => x.replace(
      "needs.rebuild_candidate.result == 'success'", "needs.rebuild_candidate.result == 'failure'")],
    ["preflight permits Tag wheel build", x => x.replace(
      "github.event_name == 'workflow_dispatch' && !inputs.recover_tag", "true")],
    ["Rust publish recompiles admitted crate", x => x.replace(
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io --locked --no-verify',
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io --locked')],
    ["Rust retry ignores published crate digest", x => x.replace(
      'echo "$expected  $RUNNER_TEMP/published.crate" | sha256sum -c -', 'echo unchecked-public-crate')],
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
    ["Rust package digest is not checked", x => x.replace(
      "sha256sum -c SHA256SUMS", "echo skip-checksum")],
    ["Rust publishes workspace directly", x => x.replace(
      'cargo publish --manifest-path "$RUNNER_TEMP/quprs-crate/Cargo.toml" --registry crates-io',
      'cargo publish --manifest-path rust/Cargo.toml --registry crates-io')],
    ["Rust rechecks mutable main after successful PyPI upload", x => x.replace(
      'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"',
      'test "$(git rev-parse HEAD)" = "$(git rev-parse refs/remotes/origin/main)"')],
    ["GitHub Release created before Rust publish", x => x.replace(
      "needs: [verify_release_ref, rust_preflight, publish, publish_crates_io, docker_release, pages_release]",
      "needs: [verify_release_ref, rust_preflight, publish, docker_release, pages_release]")],
    ["GitHub Release without Docker readback", x => x.replace("needs.docker_release.outputs.verified == 'true'", "true")],
    ["GitHub Release without Docs readback", x => x.replace("needs.pages_release.outputs.docs_verified == 'true'", "true")],
    ["GitHub Release without Browser readback", x => x.replace("needs.pages_release.outputs.browser_verified == 'true'", "true")],
    ["GitHub Release bypasses final guard", x => x.replace('run: test "$COMPLETE" = true', 'run: echo unchecked')],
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
    const ordinary = getJob(yaml, "candidate_artifacts");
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
    ["missing recovery signed tag verification", ["git/tags/$tag_obj", "missing-tag-verification"]],
    ["missing crate identity comparison", ['cmp "$RUNNER_TEMP/original-crate/', 'true # "$RUNNER_TEMP/original-crate/']],
    ["missing explicit publish opt-in", ["if: inputs.perform_publish == true", "if: true"]],
    ["recovery release notes omit exact Python version", ['echo "python_version=$(cd release-source && python3 scripts/release_version.py --kind python)" >> "$GITHUB_OUTPUT"', "echo missing-version"]],
  ]) {
    const [needle, substitute] = replacement;
    // Mutate only the recovery lane. The ordinary publisher independently
    // verifies its signed tag and may contain the same command.
    const recovery = getJob(publishYaml, "recover_crates_io");
    const recoveredRelease = getJob(publishYaml, "recover_github_release");
    const owner = recovery.includes(needle) ? recovery : recoveredRelease;
    const changed = publishYaml.replace(owner, () => owner.replace(needle, substitute));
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

// Publisher policy and real packaging inputs have different PR owners.
{
  const publish = fs.readFileSync(".github/workflows/python-publish.yml", "utf8");
  const artifact = fs.readFileSync(".github/workflows/release-artifact-ci.yml", "utf8");
  const fast = fs.readFileSync(".github/workflows/dev-fast.yml", "utf8");
  const verifyRouting = (pub, pkg, dev) => {
    const pr = pkg.split(/^  pull_request:/m)[1]?.split(/^\S/m)[0] || "";
    assert.doesNotMatch(pub, /^  pull_request:/m, "Publisher must not run on PRs");
    assert.match(pr, /\n    branches: \[dev\]/);
    assert.doesNotMatch(pr, /^      - '(?:scripts\/test_release_ready_policy\.js|\.github\/workflows\/python-publish\.yml|scripts\/prepare_admitted_release\.py|scripts\/prepare_release_candidate\.py)'$/m,
      "Publication-only edits must not schedule the complete package build matrix");
    for (const path of [".github/workflows/release-artifact-ci.yml",
        ".github/workflows/platform-wheel-ci.yml", "scripts/release_artifact_smoke.py",
        "scripts/stage_native_wheel_source.py", "scripts/stage_rust_crate_candidate.py",
        "scripts/seal_sdist_lock.py", "scripts/seal_native_wheel_notices.py",
        "scripts/inspect_native_wheel.py", "scripts/check_installed_typing.py",
        "src/QuPRS/py.typed", "scripts/verify_macos_wheel_support.py",
        "test/test_macos_wheel_support.py", "rust/Cargo.toml", "src/QuPRS/_version.py",
        "pyproject.toml", "MANIFEST.in", "scripts/release_version.py",
        "scripts/fetch_gpmc_wheel_source.sh", "scripts/install_linux_deps.sh"]) {
      assert.ok(pr.includes("      - '" + path + "'\n"), "Missing package PR trigger " + path);
    }
    for (const path of [".github/workflows/python-publish.yml",
        "scripts/test_release_ready_policy.js", "scripts/prepare_admitted_release.py",
        "scripts/prepare_release_candidate.py", "scripts/verify_release_artifact_workflow_parity.py",
        "scripts/reconcile_pypi_artifacts.py"]) {
      assert.ok(dev.includes("      - '" + path + "'\n"), "Missing Dev Fast policy trigger " + path);
    }
    assert.match(dev, /^        run: node scripts\/test_release_ready_policy\.js$/m,
      "Dev Fast must execute the policy negative suite");
    assert.match(pub, /^  push:\n    tags:\n      - 'v\*'$/m);
    assert.match(pkg, /^  workflow_call:$/m);
    assert.match(pkg, /cancel-in-progress: \$\{\{ github\.event_name == 'pull_request' && github\.event\.pull_request\.base\.ref == 'dev' \}\}/);
  };
  verifyRouting(publish, artifact, fast);
  assert.throws(() => verifyRouting(publish.replace("  workflow_dispatch:", "  pull_request:\n  workflow_dispatch:"), artifact, fast), undefined, "Publisher PR trigger");
  assert.throws(() => verifyRouting(publish, artifact.replace("      - 'scripts/release_artifact_smoke.py'\n", "      - 'scripts/release_artifact_smoke.py'\n      - '.github/workflows/python-publish.yml'\n"), fast), undefined, "Duplicate heavy matrix on publisher-only change");
  assert.throws(() => verifyRouting(publish, artifact.replace("      - 'scripts/release_artifact_smoke.py'\n", ""), fast), undefined, "Lost real package input");
  assert.throws(() => verifyRouting(publish, artifact, fast.replace("      - '.github/workflows/python-publish.yml'\n", "")), undefined, "Publisher policy change must still trigger CI");
  assert.throws(() => verifyRouting(publish, artifact, fast.replace("run: node scripts/test_release_ready_policy.js", "run: echo skipped")), undefined, "Policy test must never be replaced with a no-op");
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
    'solver-cross-backend-conformance', 'paper-python-fidelity',
    'wmc-conservative-policy'
  ]) {
    const source = fs.readFileSync('.github/workflows/'+name+'.yml', 'utf8');
    assert.match(source, /^  workflow_dispatch:/m, 'missing research replay '+name);
    assert.doesNotMatch(source, /^  push:/m, 'retired branch trigger returned '+name);
    assert.doesNotMatch(source, /^  pull_request:/m, 'retired PR trigger returned '+name);
  }
  const fixed = fs.readFileSync('.github/workflows/fixed-host-solver-validation.yml','utf8');
  assert.match(fixed, /if: inputs\.mode == 'hosted'/);
  assert.match(fixed, /inputs\.mode == 'fixed-host'/);
  const browser = fs.readFileSync('.github/workflows/browser-workbench.yml','utf8');
  assert.match(browser, /rustc -vV > build-evidence\/rustc-vV\.txt/);
  assert.match(browser, /COPYRIGHT\.html.*COPYRIGHT-library\.html.*build-evidence\//);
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
  assert.equal((browser.match(/test "\$LEGACY_RELEASE_SOURCE" = true/g)||[]).length,2);
  for(const name of ['codspeed','dev-fast','pytest']) {
    const workflow=fs.readFileSync('.github/workflows/'+name+'.yml','utf8');
    assert.match(workflow,/sudo --preserve-env=GITHUB_ACTIONS,RUNNER_ENVIRONMENT sh scripts\/install_linux_deps\.sh --apt-packages cmake libgmp-dev libmpfr-dev zlib1g-dev/);
  }
  const fast=fs.readFileSync('.github/workflows/dev-fast.yml','utf8');
  assert.ok(fast.includes('python3 scripts/test_install_linux_deps.py'));
}

// Historical relink delta is tested by the existing release policy owner.
require("node:child_process").execFileSync("python3", ["scripts/test_release_relink_delta.py"], {stdio:"inherit"});


// Release-only delivery is staged from existing matrix artifacts, not a new
// daily PR lane or an implicit publisher.
{
  const release=fs.readFileSync(".github/workflows/release-ready-main.yml","utf8");
  const producer=fs.readFileSync("scripts/prepare_release_candidate.py","utf8");
  assert.match(release,/needs: \[release-ready, browser-fallback\]/);
  assert.match(release,/needs\.release-ready\.outputs\.delivery == 'true'/);
  assert.match(release,/needs\.release-ready\.outputs\.browser_run == ''/);
  assert.match(release,/workflow_call:\n    inputs:\n      tag_rebuild:/);
  assert.match(release,/tag_rebuild: \$\{\{ inputs\.tag_rebuild \|\| false \}\}/);
  assert.match(release,/allow_dev_reuse: \$\{\{ !inputs\.tag_rebuild \}\}/);
  assert.match(release,/prepare_release_candidate\.py stage/);
  assert.match(release,/prepare_release_candidate\.py finalize/);
  assert.doesNotMatch(release,/contents: write|id-token: write|cargo publish|twine upload/);
  assert.match(producer,/version_key\(version\)>version_key\(previous\["version"\]\)/);
  assert.match(producer,/distribution_authorized":False,"publication_authorized":False/);
}


// Stable publication is part of the same signed Tag workflow, not a downstream
// event that requires an already-public official Release.
{
  const docker = fs.readFileSync(".github/workflows/docker-build.yml", "utf8");
  const docs = fs.readFileSync(".github/workflows/docs-release-publish.yml", "utf8");
  const website = fs.readFileSync(".github/workflows/website-publish.yml", "utf8");
  for (const lane of [docker,docs]) {
    assert.match(lane, /^  workflow_call:$/m);
    assert.doesNotMatch(lane, /^  (?:push|workflow_run):/m);
    assert.match(lane, /GITHUB_WORKFLOW_REF.*python-publish\.yml@refs\/tags/);
  }
  assert.doesNotMatch(docker, /releases\/tags\/\$RELEASE_TAG/);
  assert.match(docker, /\.object\.sha == \$head and \.verification\.verified == true/);
  assert.match(docker, /build-digest:\n    needs: \[test, ci-impact\]\n    if: needs\.ci-impact\.outputs\.release_tag != ''/);
  assert.match(docker, /ref: \$\{\{ needs\.ci-impact\.outputs\.release_sha \}\}/);
  assert.match(docker, /merge:\n    needs: \[build-digest, ci-impact\]/);
  assert.match(docker, /docker logout ghcr\.io\n          docker logout/);
  assert.match(docker, /value: \$\{\{ jobs\.merge\.outputs\.verified \}\}/);
  assert.match(docs, /jobs\.publish\.outputs\.verified \|\| jobs\.admission\.outputs\.existing_verified/);
  assert.match(docs, /jobs\.browser-stable\.outputs\.verified/);
  assert.match(website, /name: release-source-admitted/);
  assert.match(website, /name: tested-stable-browser-site/);
  assert.match(website, /jobs\.publish\.outputs\.verified/);
  assert.match(fs.readFileSync(".github/workflows/python-publish.yml","utf8"),
    /Use the original signed Tag publisher rerun for v0\.18\.3 and later/);
}
