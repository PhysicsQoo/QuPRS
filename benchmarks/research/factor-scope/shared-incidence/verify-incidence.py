"""Compare true encoder-emitted AND descriptors to ordered-clause ingress."""
from fractions import Fraction
from collections import defaultdict
from pathlib import Path
from statistics import median
import json, re, sys
runs=defaultdict(dict)
for line in Path(sys.argv[1]).read_text().splitlines():
    r=json.loads(line)
    if 'case' in r:
        assert (r['round'],r['arm']) not in runs[r['case']]
        runs[r['case']][r['round'],r['arm']]=r
assert set(runs)=={'eq','wstate8','qaoa7'}
pat=lambda k,s:re.search(k,s)[1]
for phase,rs in runs.items():
    def attrs(r):
        s=r["stderr"]
        assert r['rc']==0 and re.search(r"DAG_CHECK (equivalent|not_equivalent) solver_invoked=true",r['stdout']),r
        assert 'rawmocs_route=Prejoin' in s
        count=tuple(map(Fraction,pat(r'E2E_METRIC count=\(([^)]+)\)',s).split(', ')))
        vals=tuple(pat(k,s) for k in [r'E2E_METRIC residual=(\w+)',r'norm_exponent_twice=(\d+)',r'research_and_sites: (Some\(\d+\)|None)',r'research_xor_sites: (Some\(\d+\)|None)',r'research_xor_fallback_tables: (Some\(\d+\)|None)'])
        return (count,vals,r['stdout'])
    refs=[]
    accepted=[]
    skipped=[]
    for i in range(8):
        a,b=(rs[i,k] for k in ['and-source-provenance','and-shared-incidence'])
        assert attrs(a)==attrs(b)
        assert 'research_shared_incidence_visits: None' in a['stderr']
        skipped.append(int(pat(r'research_shared_incidence_visits: Some\((\d+)\)',b['stderr'])))
        assert pat(r'research_reused_and_provenance: (Some\(\d+\)|None)',a['stderr'])==pat(r'research_reused_and_provenance: (Some\(\d+\)|None)',b['stderr'])
        accepted.append(int(pat(r'research_reused_and_provenance: Some\((\d+)\)',b['stderr'])))
        eliminated=int(pat(r'research_inline_and_clauses: Some\((\d+)\)',b['stderr']))
        assert eliminated>0 and eliminated%3==0
        assert eliminated==int(pat(r'research_inline_and_clauses: Some\((\d+)\)',a['stderr']))
        refs.append(eliminated)
        if i==7:
            hs=[pat(r'cnf_sha256=(\w+) header=Some',r['stderr']) for r in (a,b)]
            assert hs[0]==hs[1]
            def trace(r):
                return [x for x in r['stderr'].splitlines() if x.startswith(('ORDER_WITNESS','PLAN_WITNESS'))]
            t,u=trace(a),trace(b)
            assert t and any(x.startswith("PLAN_WITNESS") for x in t) and t==u
    assert len(set(refs))==len(set(accepted))==len(set(skipped))==1
    assert skipped[0]=={'eq':2750,'wstate8':570,'qaoa7':1703}[phase]
    print('incidence visits in the omitted second pass',skipped[0])
    expected={'eq':(98,84),'wstate8':(36,36),'qaoa7':(135,135)}[phase]
    assert (refs[0]//3,accepted[0])==expected
    print('declared vs reused',*expected,'non-admitted',expected[0]-expected[1])
    print(phase,'8/8 pairs exact (7 timed + 1 shadow/trace)','same literal-transport boundary',hs[0])
    for k in ['and-source-provenance','and-shared-incidence']:
        windows=[rs[i,k] for i in range(7)]
        print(k,'wall p50 ms',median(x['wall_ns'] for x in windows)/1e6,'RSS p50 KiB',median(x['rss_kib'] for x in windows))
