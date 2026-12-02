'use strict';

// Diagnostic labels do not waive any required job or change its conclusion.
// A failed test command is not proof of a wrong scientific verdict, and a
// generic cancellation/exit code is not proof of a timeout.
function classify(job) {
  const failed=(job.steps||[]).find(s=>s.conclusion==='failure'||s.conclusion==='timed_out');
  const step=failed?.name||null;
  if(job.status!=='completed') return {classification:'INCOMPLETE',step};
  switch(job.conclusion) {
    case 'success': return {classification:'PASS',step};
    case 'skipped': return {classification:'SKIPPED',step};
    case 'timed_out': return {classification:'TIMEOUT',step};
    case 'cancelled': return {classification:'CANCELLED',step};
    case 'action_required': case 'startup_failure': case 'stale':
      return {classification:'INFRASTRUCTURE_OR_SCHEDULING_FAILURE',step};
    case 'failure': break;
    default: return {classification:'INCONCLUSIVE',step};
  }
  if(failed?.conclusion==='timed_out') return {classification:'TIMEOUT',step};
  if(!step) return {classification:'UNCLASSIFIED_FAILURE',step};
  if(/^(Install system dependencies|Install native build dependencies)/i.test(step))
    return {classification:'DEPENDENCY_SETUP_FAILURE',step};
  if(/^(Prepare pinned CodSpeed tools|Restore pinned Ganak archive|Set up Python|Set up Rust|Setup Python)/i.test(step))
    return {classification:'INFRASTRUCTURE_OR_INTEGRITY_FAILURE',step};
  if(/CodSpeed.*(Simulation|WallTime|CPU|Memory|measurement)|Run official CodSpeed CLI|Run benchmarks/i.test(step))
    return {classification:'MEASUREMENT_EXECUTION_FAILURE',step};
  if(/^(Run tests|Run Rust source tests|Validate extracted quprs Rust crate)/i.test(step))
    return {classification:'TEST_EXECUTION_FAILURE',step};
  if(/^(Audit representative benchmark outcomes|Validate coverage XML|Select only successful attempt-scoped evidence|Require each selected experiment)/i.test(step))
    return {classification:'EVIDENCE_FAILURE',step};
  return {classification:'UNCLASSIFIED_FAILURE',step};
}
function classifyJobs(jobs) {
  return jobs.filter(j=>j.status==='completed').map(j=>({
    id:j.id,name:j.name,status:j.status,conclusion:j.conclusion,...classify(j)
  }));
}
module.exports={classify,classifyJobs};
