const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {open}=require('./harness.cjs');
const q=(g,n=1)=>'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q['+n+'];\n'+g.replaceAll(';',';\n');
const out=process.env.QUWEB_QA_OUT,dist=process.env.QUWEB_DIST;
const digest=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
(async()=>{
 const h=await open(),rows=[];
 try{
  const meta=JSON.parse(fs.readFileSync(path.join(dist,'build-provenance.json')));
  assert.equal(meta.rawmocs_version,'0.5.0');assert.equal(meta.source_sha,process.env.QUWEB_SOURCE_SHA||process.env.GITHUB_SHA);
  assert.equal(meta.phase_wasm_sha256,digest(path.join(dist,'engines/phase.wasm')));
  assert.equal(meta.core_wasm_sha256,digest(path.join(dist,'pkg/quprs_web_bg.wasm')));
  assert.equal(await h.page.locator('#solver').inputValue(),'gpmc');
  const request=(a,b,mode,solver,strategy='difference')=>({circuit1:a,circuit2:b,mode,solver,strategy,distance_tolerance:1e-8,rr_tolerance:1e-10});
  const fixtures=[['HH',q('h q[0];h q[0];'),q(''),'equivalent'],['T',q('t q[0];'),q(''),'not_equivalent'],['tiny',q('u1(0.'+'0'.repeat(399)+'1) q[0];'),q(''),'equivalent'],['CX_CZ',q('cx q[0],q[1];',2),q('cz q[0],q[1];',2),'not_equivalent']];
  for(const [name,a,b,want] of fixtures)for(const strategy of ['difference','proportional']){
   let pair=[];
   for(const solver of ['gpmc','rawmocs']){
    const r=await h.run(request(a,b,'wmc',solver,strategy),15000);
    assert(!r.error,JSON.stringify({name,solver,r}));assert.equal(r.report.status,want);
    assert.equal(r.report.requested_solver,solver);assert.equal(r.report.actual_solver,solver);assert.equal(r.report.solver_invoked,true);
    if(solver==='rawmocs')assert.equal(r.report.solver_version,'0.5.0');
    pair.push(r.report);rows.push({name,solver,strategy,report:r.report});
   }
   for(const k of ['status','numerical_verdict','qubits','distance_kind'])assert.equal(pair[0][k],pair[1][k]);
   if(pair[0].distance_estimate!==null&&pair[1].distance_estimate!==null)assert(Math.abs(pair[0].distance_estimate-pair[1].distance_estimate)<=1e-12);
  }
  for(const [g,want] of [['h q[0];h q[0];','equivalent'],['t q[0];','not_equivalent'],['h q[0];','unknown']]){
   const r=await h.run(request(q(g),q(''),'reduction','rawmocs'),10000);
   assert.equal(r.report.status,want);assert.equal(r.report.actual_solver,null);assert.equal(r.report.solver_invoked,false);
   rows.push({rr:g,report:r.report});
  }
  // UI: selection, case export/import, report fingerprint and actual solver.
  const page=h.page;
  await page.locator('#left').fill(q('t q[0];'));await page.locator('#right').fill(q(''));
  await page.locator('#mode').selectOption('wmc');await page.locator('#solver').selectOption('rawmocs');
  await page.locator('#run').click();await page.waitForFunction(()=>document.querySelector('#state').textContent==='Completed.',{},{timeout:20000});
  assert((await page.locator('#timing').textContent()).includes('RaWMoCS'));
  const download=page.waitForEvent('download');await page.locator('#download').click();await(await download).saveAs(path.join(out,'raw-report.json'));
  const report=JSON.parse(fs.readFileSync(path.join(out,'raw-report.json')));
  assert.equal(report.request.solver,'rawmocs');assert.equal(report.actual_solver,'rawmocs');
  assert.equal(report.provenance.rawmocs_wasm_sha256,meta.rawmocs_wasm_sha256);
  assert.equal(report.provenance.request_sha256,crypto.createHash('sha256').update(JSON.stringify(report.request)).digest('hex'));
  const caseDownload=page.waitForEvent('download');await page.locator('#exportCase').click();await(await caseDownload).saveAs(path.join(out,'raw-case.json'));
  await page.locator('#solver').selectOption('gpmc');assert(await page.locator('#download').isDisabled());
  await page.locator('#caseFile').setInputFiles(path.join(out,'raw-case.json'));
  await page.waitForFunction(()=>document.querySelector('#state').textContent.includes('Imported case'));
  assert.equal(await page.locator('#solver').inputValue(),'rawmocs');assert(await page.locator('#download').isDisabled());
  // Deny only the official solver worker. Must fail rather than use GPMC.
  await page.route('**/rawmocs-v0.5.0/worker.js*',r=>r.abort());
  const failed=await h.run(request(q('t q[0];'),q(''),'wmc','rawmocs'),10000);
  assert(failed.error&&!failed.report,JSON.stringify(failed));
  await page.unroute('**/rawmocs-v0.5.0/worker.js*');
  const timeout=await h.run(request(q('t q[0];'),q(''),'wmc','rawmocs'),1);
  assert.equal(timeout.code,'TIMEOUT');assert(!timeout.report);
  const recovered=await h.run(request(q('t q[0];'),q(''),'wmc','rawmocs'),15000);
  assert.equal(recovered.report.actual_solver,'rawmocs');
  console.log('W4_PRODUCTION_BROWSER_E2E_PASS',rows.length);
 }finally{fs.writeFileSync(path.join(out,'w4-browser.json'),JSON.stringify(rows,null,2));await h.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
