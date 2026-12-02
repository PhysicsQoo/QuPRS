'use strict';

// Conservative post-merge Pytest source gate. Unlike CodSpeed, changes to
// arbitrary test/**, fixtures, build scripts and metadata are NEVER ignored.
// Only exact-head Release-Ready ownership, admitted exact-tree promotions,
// and verified full-file Rustdoc changes may skip a standalone push matrix.
// Reusable/manual calls always run full.
const {isRustDocOnlyChange} = require('./codspeed-pr-impact.cjs');
const validSHA = s => typeof s === 'string' && /^[0-9a-f]{40}$/.test(s) &&
  s !== '0'.repeat(40);

const slots=['3.11','3.12','3.13','3.14'].flatMap(py=>
  ['ubuntu-latest','ubuntu-24.04-arm','macos-15-intel','macos-15'].map(os=>
    'Source correctness / build ('+py+', '+os+')'));
function successfulJob(jobs, name, runId) {
  const match=jobs.filter(j=>j.name===name);
  return match.length===1 && match[0].status==='completed' &&
    match[0].conclusion==='success' && match[0].run_id===runId;
}
function completeSourceMatrix(jobs, runId) {
  return Array.isArray(jobs) &&
    jobs.filter(j=>j.name.startsWith('Source correctness / build (')).length===16 &&
    slots.every(name=>successfulJob(jobs,name,runId)) &&
    successfulJob(jobs,'Source correctness / Pytest push source admission',runId);
}
async function exactReleaseRuns(github, owner, repo, head) {
  const response=await github.rest.actions.listWorkflowRuns({
    owner,repo,workflow_id:'release-ready-main.yml',event:'pull_request',
    head_sha:head,per_page:100});
  const d=response?.data, runs=d?.workflow_runs;
  if (!Array.isArray(runs) || runs.length>=100 || d.total_count!==runs.length)
    throw Error('Unverifiable Release-Ready inventory');
  return runs.filter(r=>r.event==='pull_request' && r.head_sha===head &&
    r.head_branch==='dev' && r.path==='.github/workflows/release-ready-main.yml' &&
    r.head_repository?.full_name===owner+'/'+repo &&
    Number.isSafeInteger(r.id) && r.id>0 && Number.isSafeInteger(r.run_attempt) &&
    r.run_attempt>0);
}
async function releaseJobs(github, owner, repo, runId) {
  return github.paginate(github.rest.actions.listJobsForWorkflowRun,
    {owner,repo,run_id:runId,filter:'latest',per_page:100});
}

// On a dev push with an existing exact-head main promotion, delegate the
// source matrix to the actual scheduled Release-Ready run. This is a
// responsibility transfer, NEVER reuse of pending evidence or a science PASS.
// An absent/ambiguous/cancelled/failed owner falls back to the standalone matrix.
// Allow only a short bounded scheduling race; no waiting for native builders.
async function activeReleaseOwner({github,owner,repo,head,wait}) {
  if (typeof github.rest.pulls?.list!=='function') return null;
  for (let poll=0; poll<3; poll++) {
    const response=await github.rest.pulls.list({owner,repo,state:'open',
      head:owner+':dev',base:'main',per_page:100});
    const prs=response?.data;
    if (!Array.isArray(prs) || prs.length>=100 || prs.length>1) return null;
    // Do not wait on ordinary dev pushes without a promotion PR.
    if (prs.length===0) return null;
    const pr=prs[0];
    if (pr.state!=='open' || pr.head?.ref!=='dev' || pr.base?.ref!=='main' ||
        pr.head?.repo?.full_name!==owner+'/'+repo ||
        pr.base?.repo?.full_name!==owner+'/'+repo ||
        !validSHA(pr.base?.sha) || !Number.isSafeInteger(pr.number) || pr.number<1)
      return null;
    if (pr.head.sha===head) {
      const runs=await exactReleaseRuns(github,owner,repo,head);
      const matches=runs.filter(r=>Array.isArray(r.pull_requests) &&
        r.pull_requests.some(p=>p.number===pr.number &&
          p.head?.sha===head && p.base?.sha===pr.base.sha));
      // More than one live owner is ambiguous. Never choose by list order.
      const active=matches.filter(r=>['queued','in_progress'].includes(r.status));
      if (active.length>1) return null;
      if (active.length===1) {
        const r=active[0];
        return {runId:r.id,attempt:r.run_attempt,head,pr:pr.number,pending:true};
      }
      for (const r of matches.filter(r=>r.status==='completed' && r.conclusion==='success')) {
        const jobs=await releaseJobs(github,owner,repo,r.id);
        if (completeSourceMatrix(jobs,r.id))
          return {runId:r.id,attempt:r.run_attempt,head,pr:pr.number,pending:false};
      }
      if (matches.length) return null;
    }
    if (poll<2) await wait(2000);
  }
  return null;
}

// Responsibility handoff, not a claim of new post-merge measurement.
// Only normal same-repository dev -> main merge commits whose exact tree was
// already exercised by Release-Ready can omit the duplicate push matrix.
// Any unavailable, ambiguous, incomplete or non-successful receipt runs full.
async function admittedMainPromotion({github, owner, repo, before, after}) {
  const args = {owner, repo};
  const merged = (await github.rest.repos.getCommit({...args,ref:after})).data;
  if (merged?.sha !== after || !Array.isArray(merged.parents) ||
      merged.parents.length !== 2 || merged.parents[0]?.sha !== before ||
      !validSHA(merged.parents[1]?.sha) || !validSHA(merged.commit?.tree?.sha)) return null;
  const head = merged.parents[1].sha;
  const associated = (await github.rest.repos.listPullRequestsAssociatedWithCommit({
    ...args,commit_sha:after,per_page:100
  })).data;
  if (!Array.isArray(associated) || associated.length >= 100) return null;
  const matching = associated.filter(p=>p.merge_commit_sha===after && p.merged_at &&
    p.base?.ref==='main' && p.head?.ref==='dev' && p.head?.sha===head &&
    p.base?.repo?.full_name===owner+'/'+repo && p.head?.repo?.full_name===owner+'/'+repo &&
    Number.isSafeInteger(p.number) && p.number>0);
  if (matching.length !== 1) return null;
  const pr=matching[0];
  const origin=(await github.rest.repos.getCommit({...args,ref:head})).data;
  if (origin?.sha!==head || origin.commit?.tree?.sha!==merged.commit.tree.sha) return null;
  // The API's pull_requests association can be updated after a merge.
  // Bind instead to the immutable exact dev HEAD, successful release parity
  // and Required jobs, plus the independently verified merged PR and tree.
  const eligible=(await exactReleaseRuns(github,owner,repo,head))
    .filter(r=>r.status==='completed' && r.conclusion==='success');
  for (const run of eligible) {
    const jobs=await releaseJobs(github,owner,repo,run.id);
    if (!completeSourceMatrix(jobs,run.id) ||
        !successfulJob(jobs,'Release builder/drift parity',run.id) ||
        !successfulJob(jobs,'Release policy negative tests',run.id) ||
        !successfulJob(jobs,'Release-Ready / Required',run.id)) continue;
    return {runId:run.id, attempt:run.run_attempt, head, tree:merged.commit.tree.sha, pr:pr.number};
  }
  return null;
}

module.exports = async function decidePytestPush({github, context, forceFullMatrix = false,
    wait = ms => new Promise(resolve=>setTimeout(resolve,ms))}) {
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

  if (ref==='refs/heads/dev') {
    try {
      const handoff=await activeReleaseOwner({github,owner,repo,head:after,wait});
      if (handoff) return {...skip('Release-Ready owns exact dev source; PR #'+handoff.pr+
        ' run '+handoff.runId+' attempt '+handoff.attempt+' head '+handoff.head+
        (handoff.pending?'. DELEGATED_PENDING: no source result claimed; required Release-Ready remains authoritative.':
          '. Complete source matrix verified; no new standalone source measurement claimed.')),handoff};
    } catch (_) { /* Unavailable owner evidence: standalone gate remains full. */ }
  }

  if (ref==='refs/heads/main') {
    try {
      const handoff=await admittedMainPromotion({github,owner,repo,before,after});
      if (handoff) return {...skip('Release-Ready owns exact-tree main promotion; '+
        'PR #'+handoff.pr+' run '+handoff.runId+' attempt '+handoff.attempt+
        ' measured '+handoff.head+' tree '+handoff.tree+
        '. No new post-merge source measurement is claimed.'), handoff};
    } catch (_) { /* Missing API/evidence: retain the conservative source gate. */ }
  }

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
