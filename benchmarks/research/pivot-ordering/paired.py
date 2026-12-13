from cartan import *
def test(k,e,mode,i=0,cap=False):
 extra={'MODE':mode}
 if cap:extra['CAPTURE']=str(D6/f'{k}-{e}-p7{mode}')
 if e=='both':extra.update(TURN_SINGLE='1',TURN_SIGN='1')
 if mode=='rank':extra.update(LOCAL_GRID='1',PIVOT_LOAD='first')
 return run(k,e,mode,i,'p7cap' if cap else 'paired',bin='original' if mode=='orig' else 'quarter',extra=extra)
if __name__=='__main__':
 keys=[f(b) for b in [0,1] for f in (lambda b:chain(32,b),lambda b:magnet(16,b),lambda b:cartan(22,b))]
 for k in keys+['7e49','ac83','e01c','466d']:
  for e in ['ref','both']:
   for m in ('rank','orig','gpmc') if k in keys else ('rank','orig'):
    x=test(k,e,m,cap=True)
    assert x['rc']==0 and 'equivalent' in x['out']
 for i in range(7):
  for k in keys[::(-1)**i]:
   for e in ['ref','both'][::(-1)**i]:
    for m in ['orig','rank'][::(-1)**i]:
     x=test(k,e,m,i)
     assert x['out'].split()[1]==('not_equivalent' if k.endswith('1') else 'equivalent')
