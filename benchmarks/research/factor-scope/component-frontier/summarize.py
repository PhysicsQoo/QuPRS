import json,re,sys
from collections import defaultdict
from statistics import median
from decimal import Decimal as D, localcontext
from pathlib import Path
for f in sys.argv[1:]:
 data=defaultdict(list)
 for s in Path(f).read_text().splitlines():
   t=json.loads(s);data[t['arm']].append(t)
 print(f)
 base=next(t for t in data['once'] if t['rc']==0)
 for k,v in data.items():
  good=[t for t in v if t['rc']==0]; print(k,len(good),len(v),end=' ')
  if not good:print('NONE');continue
  print('wall [ms]',*[round(x,3) for x in (median(t['elapsed_ns'] for t in good)/1e6,min(t['elapsed_ns'] for t in good)/1e6,max(t['elapsed_ns'] for t in good)/1e6)],'RSS KiB',int(median(t['peak_child_rss_kib'] for t in good)))
  metrics={key:[] for key in ['local_ns','choose_ns','restrict_ns','execute_ns','partition_ns','work','peak','joins','ops','visits','join_visits','parse_proxy']}
  for t in good:
   for key in metrics:
    matches=[]
    for c in t['children']:
      rg=(r'BEFORE_SOLVE_PROXY_NS (\d+)' if key=='parse_proxy' else rf'(?<!\w){key}\s*[=:]\s*(\d+)')
      matches.extend(map(int,re.findall(rg,c['stderr'])))
    if matches: metrics[key].append((max if key=='peak' else sum)(matches))
  print({x:int(median(y)) for x,y in metrics.items() if y})
  with localcontext() as p:
   p.prec=150
   dx=D(good[0]['raw_re'])-D(base['raw_re']);dy=D(good[0]['raw_im'])-D(base['raw_im'])
   den=(D(base['raw_re'])**2+D(base['raw_im'])**2).sqrt()
   v=(dx*dx+dy*dy).sqrt()
   print('SAT flags',list({t['sat'] for t in good}),'relative vs once',float(v/den) if den else None)
