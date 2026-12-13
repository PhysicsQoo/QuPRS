import ast,json,math,re,sys
from collections import Counter,defaultdict
from pathlib import Path
pat=r'^PREJOIN_SCOPE index=(\d+) pivot=(None|Some\(\d+\)) output=(\[.*?\]) input=(\[.*\]) cells=(\d+) direct=(\w+) live=(\d+)$'
for name in sys.argv[1:]:
 path=Path(name)
 e=path.read_text()
 work=defaultdict(Counter); widths=defaultdict(Counter)
 for idx,pivot,o,inp,cells,direct,live in re.findall(pat,e,re.M):
  o=ast.literal_eval(o); inp=list(map(set,ast.literal_eval(inp)))
  cells=int(cells); assert cells==2**len(o)
  union=set.union(*inp)
  p=int(pivot[5:-1]) if pivot!='None' else None
  assert union==set(o)|({p} if p is not None else set())
  intersection=set.intersection(*inp)
  label=f"{'binary' if direct=='true' else 'other'}_{'join' if p is None else 'pivot'}"
  visits=cells*(1 if p is None else 2)
  row=work[label];row.update(ops=1,visits=visits,inputs_read_bound=visits*len(inp))
  row['max_cells']=max(row['max_cells'],cells)
  row['max_live_before']=max(row['max_live_before'],int(live))
  widths[label][(len(o),len(intersection),len(inp),sum(p in s for s in inp))]+=visits
 b=re.search(r'PREJOIN_RESEARCH_BINARY ops=(\d+) visits=(\d+) join_visits=(\d+)',e)
 if b:
  values=tuple(map(int,b.groups()))
  observed=(sum(work[key]['ops'] for key in ('binary_pivot','binary_join')),
        sum(work[key]['visits'] for key in ('binary_pivot','binary_join')),work['binary_join']['visits'])
  assert values==observed,(name,values,observed)
 print(json.dumps(dict(case=path.stem,work=work,dominant_scopes={k:[(list(t),v) for t,v in h.most_common(12)] for k,h in widths.items()},binary=b.groups() if b else None)))
