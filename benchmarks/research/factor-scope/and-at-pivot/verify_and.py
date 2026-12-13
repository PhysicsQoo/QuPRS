import json,re,sys,statistics
from decimal import Decimal as D,getcontext
from fractions import Fraction
from collections import defaultdict
getcontext().prec=150
data=defaultdict(list)
for line in open(sys.argv[1]):
 r=json.loads(line)
 if 'case' in r:data[r['case']].append(r)
for case, rows in data.items():
 result={}
 for arm in ['symbolic','ordered','and','both']:
  rs=[x for x in rows if x['arm']==arm]; good=[x for x in rs if x['rc']==0 and re.search(r'^DAG_CHECK (?:equivalent|not_equivalent) solver_invoked=true',x['stdout'])]
  print(case,arm,len(good),len(rs))
  if len(good)!=len(rs):continue
  c={re.search(r'count=\(([^,]+), ([^)]+)\)',x['stderr']).groups() for x in good}
  assert len(c)==1 and len({x['stdout'] for x in good})==1
  assert all('rawmocs_route=Prejoin' in x['stderr'] for x in good)
  for x in good:
   assert 'E2E_METRIC residual=' in x['stderr']
  p=tuple(Fraction(x) for x in c.pop())
  t=[x for x in good if x['round']<7]
  y=good[-1]['stderr']; cnf=re.search(r'cnf_sha256=(\w+)',y)[1];rr=re.search(r'E2E_METRIC residual=(\w+)',y)[1]
  sites=re.search(r'research_xor_sites: (Some\(\d+\)|None)',y)[1]
  print('peek',rr,cnf,sites,re.search(r'research_and_sites: (Some\(\d+\)|None)',y)[1],'wall_med_ms',statistics.median(x['wall_ns'] for x in t)/1e6,'child_rss_median',int(statistics.median(x['rss_kib'] for x in t)))
  result[arm]=(p,good[0]['stdout'],rr,cnf)
 if len(result)==4:
  ref=result['symbolic']
  for arm,candidate in result.items():
   assert ref==candidate,(case,arm,ref,candidate)
  print('identical residual, CNF, verdict and signed complex count, all four arms')
