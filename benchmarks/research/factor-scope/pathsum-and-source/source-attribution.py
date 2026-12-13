from collections import defaultdict
from statistics import median
import json,re,sys
cols={'encoder':r'ENC_NS (\d+)','ingress':r'research_ingress_ns: Some\(\((\d+),','weight_decimal':r'research_ingress_ns: Some\(\(\d+, (\d+)','local_initial_rows':r'research_factor_init_ns: Some\((\d+)'}
d=defaultdict(lambda:defaultdict(list))
for line in open(sys.argv[1]):
    row=json.loads(line)
    if 'case' not in row or row['round']>=7 or row['rc']!=0:continue
    for k,regex in cols.items():
        match=re.search(regex,row['stderr'])
        if match:d[row['case'],row['arm']][k].append(int(match[1]))
    d[row['case'],row['arm']]['wall'].append(row['wall_ns'])
for (case,arm),metrics in d.items():
    if any(len(values)!=7 for values in metrics.values()):raise SystemExit("incomplete timing arm")
    print(case,arm,{k:round(median(v)/1e6,4) for k,v in metrics.items()})
