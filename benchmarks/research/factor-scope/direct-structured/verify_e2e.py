import json,re,statistics,sys
from collections import defaultdict
from pathlib import Path
def get(s,pat): return re.search(pat,s)[1]
def med(v):return round(statistics.median(v),5)
rows=list(map(json.loads,Path(sys.argv[1]).read_text().splitlines()))[1:]
cases=defaultdict(list)
for r in rows:cases[r['case']].append(r)
for case,rr in cases.items():
 completed=[r for r in rr if r['rc']==0 and re.search(r'^DAG_CHECK (?:not_equivalent|equivalent)(?: |$)',r['stdout'],re.M)]
 assert len(rr)==len(completed),(case,len(completed),len(rr))
 assert len({r['stdout'] for r in completed})==1
 assert all('rawmocs_route=Prejoin' in r['stderr'] for r in completed)
 assert len({get(r['stderr'],r'E2E_METRIC count=(.*)') for r in completed})==1
 assert len({get(r['stderr'],r'E2E_METRIC residual=(\w+)') for r in completed})==1
 hashes={get(r['stderr'],r'E2E_METRIC cnf_sha256=(\w+)') for r in completed if r['arm']=='text' or r['round']==7}
 assert len(hashes)==1
 print(case,'count and verdict identical',completed[0]['stdout'].strip(),'CNF',hashes.pop())
 tt={}
 for arm in ['text','direct']:
  tt[arm]={}
  sub=[r for r in completed if r['arm']==arm and r['round']<7]
  for r in sub:
   e=r['stderr']
   enc=(int(get(e,r'encode_end elapsed_us=(\d+)'))-int(get(e,r'encode_start elapsed_us=(\d+)')))/1000
   ingress, decimal=re.search(r'research_ingress_ns: Some\(\((\d+), (\d+)\)\)',e).groups()
   factor=get(e,r'research_factor_init_ns: Some\((\d+)\)')
   solve=get(e,r'returned .*? solve=Some\(([^)]+)\)')
   serialize=re.search(r'dimacs_us=(\d+)',e)
   if arm=='direct':assert not serialize
   by_key={'encode':enc,'serialize':int(serialize[1])/1000 if serialize else 0,
      'ingress':int(ingress)/1e6,'decimal':int(decimal)/1e6,'factor_init':int(factor)/1e6,
      'solve_with_ingress':float(solve)*1000,'whole':r['wall_ns']/1e6, 'rss_kib':r['rss_kib']}
   for k,v in by_key.items():tt[arm].setdefault(k,[]).append(v)
  print(arm,len(sub),{k:med(v) for k,v in tt[arm].items()})
 print('paired handoff ms (serialize + ingress) direct minus text:',med([d-s-i for d,s,i in zip(tt['direct']['ingress'],tt['text']['serialize'],tt['text']['ingress'])]))
