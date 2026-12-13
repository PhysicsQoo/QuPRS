from reduce import *
def cartan(n,b):
 a=[];c=[]
 def h(i):return f'h q[{i}];'
 def rx(i,sign):return f'rx({sign}pi/2) q[{i}];'
 def rz(i,t):return f'rz({t}) q[{i}];'
 for j in [*range(0,n-1,2),*range(1,n-1,2)]:
  i=j+1;cx=f'cx q[{j}],q[{i}];'
  u=(j+3)/128;v=(2*j+7)/128;w=(3*j+11)/256
  a.extend([cx,h(j),rz(j,u),rz(i,w),cx,rz(i,-v),cx,h(j),cx])
  c.extend([h(j),h(i),cx,rz(i,u),cx,h(j),h(i)])
  c.extend([rx(j,''),rx(i,''),cx,rz(i,v),cx,rx(j,'-'),rx(i,'-')])
  c.extend([cx,rz(i,w),cx])
 return register(f'cartan{n}_{b}',n,a,c,b)
if __name__=='__main__':
 for n in (6,22):
  for b in (0,1):
   k=cartan(n,b)
   for e in ('ref','both'):
    for m,r in [('grid','first'),('scan',''),('gpmc','')]:
     x=measure(k,e,m,r,tag='cartan',cap=True)
     print(x['err'][:310])
     if 'solver_invoked=true' not in x['out'] or 'Timeout' in x['out']:break
