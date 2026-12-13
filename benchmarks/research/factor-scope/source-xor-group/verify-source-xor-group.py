from pathlib import Path
from collections import defaultdict
from fractions import Fraction
import json,re,statistics
rs=defaultdict(dict)
for line in Path('pilot.jsonl').read_text().splitlines():
    r=json.loads(line)
    if 'case' in r: rs[r['case']][r['round'],r['arm']]=r
    else: print('PIN',line)
assert len(rs)==3
retrieve=lambda rx,s:re.search(rx,s)[1]
A,B='and-neutral-xor-filter','and-xor-source'
for case,f in rs.items():
    widths=[]
    for i in range(3):
        a,b=(f[i,k] for k in (A,B))
        for rec in (a,b):
            assert rec['rc']==0,rec
            assert 'rawmocs_route=Prejoin' in rec['stderr']
        assert a['stdout']==b['stdout']
        sa,sb=(r['stderr'] for r in (a,b))
        for key in (r'E2E_METRIC residual=(\w+)',r'norm_exponent_twice=(\d+)',r'research_and_sites: (Some\(\d+\)|None)',r'research_xor_sites: (Some\(\d+\)|None)',r'research_xor_fallback_tables: (Some\(\d+\)|None)',r'research_shared_incidence_visits: (Some\(\d+\)|None)',r'research_neutral_xor_rows: (Some\(\d+\)|None)',r'research_reused_and_provenance: (Some\(\d+\)|None)'):
            assert retrieve(key,sa)==retrieve(key,sb),(case,key)
        read_count=lambda s:tuple(map(Fraction,retrieve(r'E2E_METRIC count=\(([^)]+)\)',s).split(', ')))
        assert read_count(sa)==read_count(sb)
        assert retrieve(r'research_inline_xor_clauses: (Some\(\d+\)|None)',sa) == retrieve(r'research_inline_xor_clauses: (Some\(\d+\)|None)',sb)
        widths.append(int(retrieve(r'research_inline_xor_clauses: Some\((\d+)\)',sb)))
        if i==2:
            h=lambda s:retrieve(r'cnf_sha256=(\w+) header=Some',s)
            w=lambda s:[x for x in s.splitlines() if x.startswith(('ORDER_WITNESS','PLAN_WITNESS'))]
            assert h(sa)==h(sb)
            assert w(sa) and w(sa)==w(sb)
            print(case,h(sa),len(w(sa)),'witness lines',re.findall(r'XOR_SOURCE_GROUP rows_bypassed=\d+ reused=\d+',sb))
    print(case,'3 pairs exact; inline source rows (both arms)',widths,'pilot wall p50 ms',
          *[round(statistics.median(f[i,k]['wall_ns'] for i in range(2))/1e6,3) for k in (A,B)])
