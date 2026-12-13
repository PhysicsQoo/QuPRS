"""Summarize supported nontrivial products by operand axes (R, I, mixed)."""
import json,re,sys
from pathlib import Path
for name in sys.argv[1:]:
    t=Path(name).read_text()
    rows=re.findall(r"^PREJOIN_AXES index=(\d+) .+ identical=(\d+) axes=(\[.*?\])$",t,re.M)
    expected={int(idx):int(n) for idx,n in re.findall(r"^PREJOIN_ARITH index=(\d+) .*?cmul=(\d+)",t,re.M)}
    a=[0]*9;identical=0
    seen=set()
    for idx,same,counts in rows:
        j=int(idx); assert j not in seen; seen.add(j)
        count=json.loads(counts); assert len(count)==9
        assert expected[j]==sum(count) and 0<=int(same)<=sum(count)
        identical+=int(same)
        a=[p+q for p,q in zip(a,count)]
    assert seen and seen==set(expected)
    print(json.dumps(dict(file=Path(name).name,total=sum(a),both_mixed=a[8],
         at_least_one_axis=sum(a)-a[8],same_values=identical,ordered_axis_matrix=[a[i:i+3] for i in range(0,9,3)])))
