'use strict';

// Conservative post-merge Pytest source gate. Unlike CodSpeed, changes to
// arbitrary test/**, fixtures, build scripts and metadata are NEVER ignored.
// Only changed full-file Rustdoc lines in Rust source may skip the 16-slot
// push matrix. Reusable and manual callers always run their full matrix.
const {isRustDocOnlyChange} = require('./codspeed-pr-impact.cjs');
const validSHA = s => typeof s === 'string' && /^[0-9a-f]{40}$/.test(s) &&
  s !== '0'.repeat(40);

// Ownership routing, not a second Admission or a claim of fresh execution.
// For a dev push, defer only to the exact same-repo release PR's observed
// complete scheduled source matrix. For a main push, require the actual merged
// release PR, identical full tree and successful required source/artifact gate.
// Missing/ambiguous/stale/failed evidence always retains the standalone matrix.
const RELEASE_WORKFLOW_ID = 389243652;
const RELEASE_PATH = '.github/workflows/release-ready-main.yml';
const EXPECTED_SOURCE = ['3.11','3.12','3.13','3.14'].flatMap(py =>
  ['ubuntu-latest','ubuntu-24.04-arm','macos-15-intel','macos-15'].map(os =>
    `Source correctness / build (${py}, ${os})`));
const activeStatuses = new Set(['queued','in_progress','waiting','requested','pending']);

async function releaseOwner({github,context,before,after,owner,repo}) {
  const p=context.payload, repositoryId=p.repository?.id;
  if (!Number.isSafeInteger(repositoryId) || repositoryId<=0) return null;
  const args={owner,repo};
  const dev=context.ref==='refs/heads/dev';
  const response=dev
    ? await github.rest.pulls.list({...args,state:'open',head:owner+':dev',base:'main',per_page:100})
    : await github.rest.repos.listPullRequestsAssociatedWithCommit({...args,commit_sha:after,per_page:100});
  const prs=response?.data;
  if(!Array.isArray(prs)||prs.length>=100)return null;
  const candidates=prs.filter(x=>x.head?.ref==='dev'&&x.base?.ref==='main'&&
    x.head.repo?.id===repositoryId&&x.base.repo?.id===repositoryId&&
    x.head.repo?.full_name===owner+'/'+repo&&x.base.repo?.full_name===owner+'/'+repo&&
    validSHA(x.head.sha)&&validSHA(x.base.sha)&&Number.isSafeInteger(x.id)&&Number.isSafeInteger(x.number)&&
    (dev?x.state==='open'&&x.head.sha===after:x.state==='closed'&&x.merged_at&&x.merge_commit_sha===after));
  if(candidates.length!==1)return null;
  const pr=candidates[0],head=pr.head.sha;
  if(!dev) {
    const commit=async sha=>(await github.rest.repos.getCommit({...args,ref:sha})).data;
    const [merged,source]=await Promise.all([commit(after),commit(head)]);
    if(merged?.sha!==after||source?.sha!==head||!validSHA(merged.commit?.tree?.sha)||
      merged.commit.tree.sha!==source.commit?.tree?.sha||!Array.isArray(merged.parents)||
      merged.parents.length!==2||merged.parents[0]?.sha!==before||merged.parents[1]?.sha!==head)return null;
  }
  const runs=(await github.rest.actions.listWorkflowRuns({...args,workflow_id:RELEASE_WORKFLOW_ID,
    event:'pull_request',head_sha:head,branch:'dev',per_page:100})).data;
  if(!runs||!Array.isArray(runs.workflow_runs)||runs.total_count!==runs.workflow_runs.length||
     runs.workflow_runs.length>=100)return null;
  const matches=runs.workflow_runs.filter(r=>r.workflow_id===RELEASE_WORKFLOW_ID&&r.path===RELEASE_PATH&&
    r.repository?.id===repositoryId&&r.head_repository?.id===repositoryId&&r.event==='pull_request'&&
    r.head_sha===head&&r.head_branch==='dev'&&Number.isSafeInteger(r.id)&&Number.isSafeInteger(r.run_attempt)&&
    r.run_attempt>0&&Array.isArray(r.pull_requests)&&r.pull_requests.some(x=>x.id===pr.id&&x.number===pr.number&&
      x.head?.repo?.id===repositoryId&&x.base?.repo?.id===repositoryId&&x.head?.ref==='dev'&&
      x.head?.sha===head&&x.base?.ref==='main'&&x.base?.sha===pr.base.sha));
  if(matches.length===0)return null;
  // Only latest exact PR producer; never hide its failure behind an older PASS.
  matches.sort((a,b)=>b.id-a.id);const run=matches[0];
  const completed=run.status==='completed'&&run.conclusion==='success';
  if(!completed&&(!dev||!activeStatuses.has(run.status)||run.conclusion!==null))return null;
  const all=(await github.rest.actions.listJobsForWorkflowRunAttempt({...args,run_id:run.id,attempt_number:run.run_attempt,per_page:100})).data;
  if(!all||!Array.isArray(all.jobs)||all.total_count!==all.jobs.length||all.jobs.length>=100)return null;
  const slots=all.jobs.filter(j=>j.name?.startsWith('Source correctness / build ('));
  if(slots.length!==16||new Set(slots.map(j=>j.id)).size!==16||
     new Set(slots.map(j=>j.name)).size!==16||!EXPECTED_SOURCE.every(n=>slots.some(j=>j.name===n)))return null;
  const correct=j=>j.run_id===run.id&&j.head_sha===head&&j.run_attempt===run.run_attempt;
  if(!slots.every(j=>correct(j)&&(j.status==='completed'?j.conclusion==='success':!completed&&activeStatuses.has(j.status)&&j.conclusion===null)))return null;
  const admission=all.jobs.filter(j=>j.name==='Source correctness / Pytest push source admission');
  if(admission.length!==1||!correct(admission[0])||admission[0].status!=='completed'||admission[0].conclusion!=='success')return null;
  if(completed) {
    const final=all.jobs.filter(j=>j.name==='Release-Ready / Required');
    if(final.length!==1||!correct(final[0])||final[0].status!=='completed'||final[0].conclusion!=='success'||
      !slots.every(j=>j.steps?.filter(s=>s.name==='Run tests (Unix)'&&s.conclusion==='success').length===1))return null;
  }
  return {run:false,ownerRun:run.id,reason:(completed?'COVERED_BY_EXACT_RELEASE_MATRIX':'DELEGATED_NOT_RUN')+
    ': Release-Ready run '+run.id+' owns '+head+' (attempt '+run.run_attempt+'); no new source matrix evidence.'};
}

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
    // Fail closed when an optional ownership lookup cannot be authenticated.
    try {
      const ownerDecision=await releaseOwner({github,context,before,after,owner,repo});
      if(ownerDecision)return ownerDecision;
    } catch (_) { /* original conservative push routing remains authoritative */ }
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
