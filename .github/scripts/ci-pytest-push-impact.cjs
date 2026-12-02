'use strict';

// Conservative post-merge Pytest source gate. Unlike CodSpeed, changes to
// arbitrary test/**, fixtures, build scripts and metadata are NEVER ignored.
// Only changed full-file Rustdoc lines in Rust source may skip the 16-slot
// push matrix. Reusable and manual callers always run their full matrix.
const {isRustDocOnlyChange} = require('./codspeed-pr-impact.cjs');
const validSHA = s => typeof s === 'string' && /^[0-9a-f]{40}$/.test(s) &&
  s !== '0'.repeat(40);

module.exports = async function decidePytestPush({github, context, forceFullMatrix = false}) {
  const run = reason => ({run: true, reason});
  const skip = reason => ({run: false, reason});
  if (forceFullMatrix) return run('Reusable workflow call requires the full matrix.');
  if (context?.eventName !== 'push')
    return run('Non-push/manual event requires the full matrix.');
  const p = context.payload;
  const {owner, repo} = context.repo || {};
  const ref = context.ref;
  if (!owner || !repo || !p || !['refs/heads/main','refs/heads/dev'].includes(ref) ||
      p.ref !== ref || p.repository?.full_name !== owner + '/' + repo)
    return run('Unverifiable push branch or repository.');
  const before=p.before, after=p.after;
  if (!validSHA(before) || !validSHA(after) || before === after ||
      context.sha !== after ||
      p.created !== false || p.deleted !== false || p.forced !== false)
    return run('Missing, forced, initial, deleted or inconsistent push SHAs.');

  try {
    const response=await github.rest.repos.compareCommits({
      owner, repo, base:before, head:after, per_page:100
    });
    const d=response?.data;
    if (!d || d.status !== 'ahead' || d.behind_by !== 0 ||
        d.base_commit?.sha !== before ||
        !Number.isInteger(d.total_commits) || d.total_commits < 1 ||
        d.total_commits > 100 || d.ahead_by !== d.total_commits ||
        !Array.isArray(d.commits) || d.commits.length !== d.total_commits ||
        d.commits[d.commits.length - 1]?.sha !== after ||
        !Array.isArray(d.files) || d.files.length < 1 || d.files.length >= 300)
      return run('Incomplete, divergent, oversized or untrusted compare evidence.');
    const seen=new Set();
    for (const f of d.files) {
      const path=f?.filename;
      if (typeof path !== 'string' || !path || seen.has(path) ||
          f.status !== 'modified' || f.previous_filename)
        return run('Unknown file status, duplicate or rename in push.');
      seen.add(path);
      if (!/^rust\/[A-Za-z0-9_./-]+\.rs$/.test(path))
        return run('Non-Rustdoc or build/test/fixture input changed: ' + path);
      const load=async ref => {
        const result=await github.rest.repos.getContent({owner,repo,path,ref});
        const file=result?.data;
        if (!file || Array.isArray(file) || file.type !== 'file' ||
            file.encoding !== 'base64' || typeof file.content !== 'string' ||
            !Number.isInteger(file.size) || file.size < 0 || file.size > 150000)
          throw new Error('Unverifiable full Rust file: '+path);
        const bytes=Buffer.from(file.content.replace(/\s/g,''),'base64');
        if (bytes.length !== file.size)
          throw new Error('Incorrect Rust file size: '+path);
        const value=bytes.toString('utf8');
        if (!bytes.equals(Buffer.from(value,'utf8')))
          throw new Error('Invalid Rust UTF-8: '+path);
        return value;
      };
      if (!isRustDocOnlyChange(await load(before), await load(after)))
        return run('Non-Rustdoc source difference: ' + path);
    }
    return skip('Verified Rustdoc-only push using exact commit and complete file content (' +
      before.slice(0,12) + ' -> ' + after.slice(0,12) +
      '); omit 16-platform Pytest while Rust API documentation remains enabled.');
  } catch (error) {
    return run('Pytest source comparison unavailable; fail closed: ' +
      (error?.message || String(error)));
  }
};

/* Reuse a complete protected-dev source matrix for the identical promotion
 * tree. No polling or evidence store; unverifiable evidence runs the matrix.
 */
module.exports.findReusableDevRun = async function ({github, context}) {
  const {owner, repo} = context.repo || {};
  const fullName = owner + '/' + repo, p = context.payload || {};
  if (!owner || !repo || p.repository?.full_name !== fullName || !validSHA(context.sha)) return null;
  const pr = p.pull_request;
  let source, base;
  if (context.eventName === 'pull_request' && pr?.base?.ref === 'main' &&
      pr.head?.ref === 'dev' && pr.head.repo?.full_name === fullName &&
      pr.base.repo?.full_name === fullName) {
    source = pr.head.sha; base = pr.base.sha;
    if (!validSHA(source)) return null;
  } else if (context.eventName === 'push' && context.ref === 'refs/heads/main' &&
      p.ref === context.ref && p.after === context.sha &&
      p.created === false && p.deleted === false && p.forced === false) {
    base = p.before;
  } else return null;
  if (!validSHA(base)) return null;
  try {
    const commit = async ref => (await github.rest.repos.getCommit({owner, repo, ref})).data;
    const promotion = await commit(context.sha);
    if (promotion?.sha !== context.sha || promotion.parents?.length !== 2 ||
        promotion.parents[0].sha !== base) return null;
    source = source || promotion.parents[1].sha;
    if (!validSHA(source) || promotion.parents[1].sha !== source) return null;
    const dev = await commit(source);
    if (dev?.sha !== source || !validSHA(dev.commit?.tree?.sha) ||
        promotion.commit?.tree?.sha !== dev.commit.tree.sha) return null;
    const response = await github.rest.actions.listWorkflowRuns({
      owner, repo, workflow_id: 'pytest.yml', event: 'push',
      branch: 'dev', head_sha: source, per_page: 100
    });
    const runs = response.data?.workflow_runs;
    // Never select an older successful run to hide a newer failure.
    if (!Array.isArray(runs) || runs.length !== 1 || response.data.total_count !== 1) return null;
    const run = runs[0];
    if (!Number.isSafeInteger(run.id) || run.id <= 0 ||
        !Number.isSafeInteger(run.run_attempt) || run.run_attempt < 1 ||
        run.path !== '.github/workflows/pytest.yml' || run.event !== 'push' ||
        run.head_branch !== 'dev' || run.head_sha !== source ||
        run.repository?.full_name !== fullName || run.head_repository?.full_name !== fullName ||
        run.status !== 'completed' || run.conclusion !== 'success') return null;
    const jobs = await github.paginate(github.rest.actions.listJobsForWorkflowRun, {
      owner, repo, run_id: run.id, filter: 'latest', per_page: 100
    });
    if (!Array.isArray(jobs) || jobs.length !== 17) return null;
    const complete = (name, requiredSteps) => {
      const matches = jobs.filter(j => j.name === name);
      if (matches.length !== 1) return false;
      const j = matches[0];
      return j.run_id === run.id && j.head_sha === source &&
        Number.isSafeInteger(j.run_attempt) && j.run_attempt >= 1 && j.run_attempt <= run.run_attempt &&
        j.status === 'completed' && j.conclusion === 'success' &&
        Array.isArray(j.steps) && requiredSteps.every(name => {
          const steps = j.steps.filter(s => s.name === name);
          return steps.length === 1 && steps[0].status === 'completed' && steps[0].conclusion === 'success';
        });
    };
    if (!complete('Pytest push source admission', [
      'Test Pytest source-routing safety contracts',
      'Test coverage XML positive and failure contracts',
      'Verify exact push source before allocating 16-platform matrix'
    ])) return null;
    for (const py of ['3.11', '3.12', '3.13', '3.14']) {
      for (const os of ['ubuntu-latest', 'ubuntu-24.04-arm', 'macos-15-intel', 'macos-15']) {
        const steps = ['Check out repository code', 'Install and build (Unix)',
          'Run tests (Unix)', 'Audit representative benchmark outcomes', 'Validate coverage XML for reporting'];
        if (py === '3.12') steps.push('Verify pinned GPMC release archive and provenance',
          'Verify source default GPMC release executes and matches Python SolverAdapter',
          'Run Rust source tests (once per OS)');
        if (py === '3.12' && os === 'macos-15') steps.push('Validate extracted quprs Rust crate on macOS ARM64');
        if (!complete(`build (${py}, ${os})`, steps)) return null;
      }
    }
    return run.id;
  } catch {
    return null;
  }
};
