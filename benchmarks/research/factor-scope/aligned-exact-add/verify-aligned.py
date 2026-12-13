#!/usr/bin/env python3
import json,re,sys
from pathlib import Path

rows={}
for line in Path(sys.argv[1]).read_text().splitlines():
    r=json.loads(line)
    if 'case' in r:
        key=(r['case'],r['round'])
        assert r['arm'] not in rows.setdefault(key,{})
        rows[key][r['arm']]=r
n=0
for key, arms in rows.items():
    assert set(arms)=={'baseline','equal','nested'}
    base=arms['baseline']
    assert base['rc']==0,key
    for arm,r in arms.items():
        assert r['rc']==0 and r['stdout']==base['stdout'] and 'rawmocs_route=Prejoin' in r['stderr'], (key,arm,r['rc'])
        for label in ('E2E_METRIC count=', 'E2E_METRIC residual=', 'E2E_METRIC cnf_sha256=', 'ORDER_WITNESS ', 'PLAN_WITNESS '):
            a,b=[[line for line in run['stderr'].splitlines() if line.startswith(label)] for run in (base,r)]
            assert a==b and (a or (not label.startswith('E2E_METRIC') and key[1]!=2)),(key,arm,label)
        n+=1
print(f'{n} complete runs, {len(rows)} matching triplets')
