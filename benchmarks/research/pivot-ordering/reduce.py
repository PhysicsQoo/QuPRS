from gauge import *
def measure(k,e='ref',backend='grid',order='first',i=0,tag='reduce',cap=False):
 opts={'PIVOT_LOAD':order,'MODE':backend+'-'+order}
 if e in ['sum','both']:opts['TURN_SINGLE']='1'
 if e in ['tri','both']:opts['TURN_SIGN']='1'
 x=run(k,e,backend,i,tag,cap,bin='quarter',extra=opts)
 return x
if __name__=='__main__':
 for k in (chain(32,0),chain(24,1),magnet(16,1),gauge(24,0),'e01c','ac83','7e49'):
  for e in ['ref','tri','sum','both']:
   x=measure(k,e,cap=True,tag='reduce') if e!='ref' else measure(k,e)
   print(re.findall(r'TURN_\w+ hits=\d+|COUNT \w+ \S+ \S+',x['err']))
   if 'Timeout' in x['out']:break
