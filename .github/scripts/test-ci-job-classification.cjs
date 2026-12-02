'use strict';
const assert=require('node:assert/strict');
const {classify,classifyJobs}=require('./ci-job-classification.cjs');
const job=(conclusion,steps=[],status='completed')=>({id:1,name:'producer',status,conclusion,steps});
const failed=(name,conclusion='failure')=>({name,conclusion});
for(const [input,expected] of [
  [job('success'),'PASS'],[job('skipped'),'SKIPPED'],
  [job('timed_out'),'TIMEOUT'],[job('cancelled'),'CANCELLED'],
  [job('failure',[failed('Run tests (Unix)','timed_out')]),'TIMEOUT'],
  [job('failure',[failed('Install system dependencies (Linux)'),failed('Validate coverage XML for reporting')]),'DEPENDENCY_SETUP_FAILURE'],
  [job('failure',[failed('Prepare pinned CodSpeed tools before compilation')]),'INFRASTRUCTURE_OR_INTEGRITY_FAILURE'],
  [job('failure',[failed('CodSpeed Simulation')]),'MEASUREMENT_EXECUTION_FAILURE'],
  [job('failure',[failed('Run tests (Unix)')]),'TEST_EXECUTION_FAILURE'],
  [job('failure',[failed('Audit representative benchmark outcomes')]),'EVIDENCE_FAILURE'],
  [job('failure'),'UNCLASSIFIED_FAILURE'],[job(null,[],'in_progress'),'INCOMPLETE'],
]) assert.equal(classify(input).classification,expected);
assert.equal(classifyJobs([job('success'),job(null,[],'queued')]).length,1);
console.log('ci-job-classification: timeout, cancellation and execution/evidence separation PASS');
