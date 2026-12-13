from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'p6'))
from givens import *
def go(k,e,m,t='balance',i=0):
 return run(k,e,'grid',i,t,bin='balance',extra={'PIVOT_LOAD':m,'PIVOT':m or 'off'})
if __name__=='__main__':
 for k,encs in [(chain(32,0),['ref','plain']),(chain(24,1),['ref']),(magnet(16,0),['ref','aff']),('ac83',['ref']),('7e49',['ref'])]:
  for e in encs:
   for m in ('','tie','first'):
    x=go(k,e,m)
    if 'Timeout' in x['out']:break
