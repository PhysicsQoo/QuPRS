import json,re,sys
from pathlib import Path
from statistics import median
from collections import Counter,defaultdict
A=r'^PREJOIN_ARITH index=(\d+) pivot=(\w+) inputs=(\d+) direct=(\w+) zeros=(\d+) identity=(\d+) cmul=(\d+) absent=(\d+) merges=(\d+)$'
H=r'^PREJOIN_HEAP index=(\d+) slots=(\d+) table_bytes=(\d+) reuse=(\d+) alloc_ns=(\d+) loop_ns=(\d+)$'
for b in sys.argv[1:]:
 ar=Path(b+'-arith.log').read_text()
 heaps=[{int(i):tuple(map(int,rest)) for i,*rest in re.findall(H,Path(f'{b}-heap-{k}.log').read_text(),re.M)} for k in (1,2,3)]
 out=defaultdict(Counter); wide=[]; seen=set()
 for idx,p,arity,d,*nums in re.findall(A,ar,re.M):
  j=int(idx);seen.add(j);n=int(arity);p=p=='true';d=d=='true'
  z,i,c,a,m=map(int,nums)
  rows=[v[j] for v in heaps]
  slots,bytes_,reuse=rows[0][:3]; assert all(v[:3]==rows[0][:3] for v in rows)
  branches=slots*(1+int(p))
  reads=2*branches if d else z+i+c+a
  present=branches-a-m
  assert 0<=reuse<=present<=slots
  v=dict(ops=1,reads=reads,writes=slots,present_writes=present,zero_shortcuts=z,identity_shortcuts=i,
         full_multiply=c,pivot_add=m,table_bytes=bytes_,fresh_supported_clones=present-reuse,reused_supported_copies=reuse,
         alloc_ns=median(v[-2] for v in rows),loop_ns=median(v[-1] for v in rows))
  out[('join' if not p else 'single_pivot' if n==1 else 'multi_pivot')].update(v)
  if p and n==1 and slots==4096:wide.append(dict(index=j,**v))
 assert all(seen==set(v) for v in heaps)
 t=Counter()
 for v in out.values():t.update(v)
 print(json.dumps(dict(case=b,total=t,types=out,target=wide)))
