import collections,json,re,sys
from pathlib import Path
rx=r"^PREJOIN_ARITH index=(\d+) pivot=(\w+) inputs=(\d+) direct=(\w+) zeros=(\d+) identity=(\d+) cmul=(\d+) absent=(\d+) merges=(\d+)$"
rc=r"^PREJOIN_SCOPE index=(\d+).+ cells=(\d+) direct=(\w+) live=(\d+)$"
for name in sys.argv[1:]:
 e=Path(name).read_text()
 cells={int(i):int(c) for i,c,_,_ in re.findall(rc,e,re.M)}
 totals=collections.defaultdict(collections.Counter)
 seen=set()
 for idx,pivot,inputs,direct,*cols in re.findall(rx,e,re.M):
  idx=int(idx); assert idx not in seen;seen.add(idx)
  v=cells[idx]*(1+(pivot=='true'))
  z,i,c,a,m=map(int,cols)
  if direct=='true': assert z+i+c+a==v
  else: assert z+i+c+a<=v*int(inputs)
  assert m<=cells[idx]
  k=('binary' if direct=='true' else 'generic')+('_pivot' if pivot=='true' else '_join')
  totals[k].update(visit_slots=v,zeros=z,identity=i,complex_multiplies=c,absent_branches=a,pivot_additions=m)
 assert set(cells)==seen
 comb=collections.Counter()
 for k,x in totals.items():comb.update(x)
 print(json.dumps(dict(file=name,totals=totals,all=comb)))
