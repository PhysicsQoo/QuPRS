"""Operation-local exact-value reuse diagnostics, never timing evidence."""
import ast,json,re,sys
from collections import Counter, OrderedDict
from pathlib import Path

LINE=r'^PREJOIN_REUSE index=(\d+) pivot=(\w+) arity=(\d+) calls=(\d+) stream=(.*)$'
DIST=(1,4,16,64)
def summarize(text):
    c=Counter()
    for _,pivot,arity,n,raw in re.findall(LINE,text,re.M):
        rows=ast.literal_eval(raw.replace('false','False').replace('true','True'))
        assert len(rows)==int(n)
        ordered={}; swapped={}; left={}; right={}
        lru={k:OrderedDict() for k in DIST}
        prior=None; previous_branch={}
        for i,(cell,positive,a,b) in enumerate(rows):
            p=(a,b); q=tuple(sorted(p))
            c['full']+=1
            c['repeat_ordered']+=int(p in ordered)
            c['repeat_commuted_bound']+=int(q in swapped)
            c['seen_left_new_pair']+=int(a in left and p not in ordered)
            c['seen_right_new_pair']+=int(b in right and p not in ordered)
            if p in ordered:
                gap=i-ordered[p]
                for k in DIST:c[f'gap_le{k}']+=int(gap<=k)
            for k,m in lru.items():
                c[f'lru{k}_hits']+=int(p in m)
                if p in m:m.move_to_end(p)
                else:
                    m[p]=None
                    if len(m)>k:m.popitem(last=False)
            if prior is not None and p!=prior:
                c['adjacent_one_side_only']+=int((a==prior[0]) != (b==prior[1]))
            if pivot=='true' and arity=='2':
                if not positive:previous_branch[cell]=p
                elif cell in previous_branch:
                    x,y=previous_branch.pop(cell)
                    c['pivot_two_full']+=1
                    c['pivot_shared_one_side']+=int((a==x)!=(b==y))
                    c['pivot_identical_pair']+=int(p==(x,y))
            ordered[p]=i;swapped[q]=i;left[a]=i;right[b]=i;prior=p
        c['ops_with_full']+=1
        c['max_unique_pairs']=max(c['max_unique_pairs'],len(ordered))
    expected=sum(map(int,re.findall(r'^PREJOIN_ARITH index=\d+ .*?cmul=(\d+)',text,re.M)))
    assert expected and c['full']==expected
    return dict(c)
if __name__=='__main__':
    for name in sys.argv[1:]:
        print(json.dumps(dict(case=Path(name).stem,**summarize(Path(name).read_text()))))
