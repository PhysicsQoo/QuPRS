from fractions import Fraction as F
from pathlib import Path
P=Path(__file__).resolve().parent
def mul(x,y):
 a,b=x;c,d=y
 return a*c-b*d,a*d+b*c
for m in range(64):
 for r in range(4):
  data=(P/'cases'/f't{m}-{r}.cnf').read_text().splitlines()
  assert data[0]=='p cnf 5 8'
  cs=[[int(x) for x in l.split()[:-1]] for l in data if l[0] not in 'pc']
  ws={int(a[3]):tuple(map(F,a[4:6])) for a in map(str.split,data) if a[:3]==['c','p','weight']}
  orig={1:(F('-0.8125'),F('3.125e-67')),3:(F('2.125'),F('-3.25')),4:(-1,0),5:(0,-1)}
  seen=set()
  for x in range(32):
   b=[0]+[(x>>j)&1 for j in range(5)]
   if not all(any(b[abs(v)]==(v>0) for v in row) for row in cs):continue
   assert (x&7) not in seen
   seen.add(x&7)
   assert b[4]==b[1]^b[2] and b[5]==b[3]^b[4]
   e=r*b[3]+2*sum(b[i]*b[j] for k,(i,j) in enumerate([(1,2),(1,4),(2,4),(3,4),(3,5),(4,5)]) if (m>>k)&1)
   s=[(1,0),(0,1),(-1,0),(0,-1)][e%4];a=(1,0)
   for j in range(1,6):
    if b[j]:s=mul(s,orig.get(j,(1,0)))
    a=mul(a,ws.get(j if b[j] else -j,(1,0)))
   assert a==s
  assert len(seen)==8
print('256 CNFs, 8192 assignments, 2048 unique extensions, all complex Fraction products exact')
