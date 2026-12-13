"""Exact count replay for the off/on signed-zero partial-product pilot."""
import argparse,hashlib,json,os,re,subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('cnfs',type=Path,nargs='+')
a=p.parse_args()
for f in a.cnfs:
    results=[]
    for enabled in (False,True):
        env={k:v for k,v in os.environ.items() if not k.startswith('RAWMOCS_RESEARCH_')}
        if enabled:env.update(RAWMOCS_RESEARCH_AXIS_PARTIAL='1',RAWMOCS_RESEARCH_AXIS_PROBE='1')
        r=subprocess.run([str(a.binary.resolve()),'prejoin',str(f.resolve())],env=env,text=True,capture_output=True,timeout=6,check=True)
        results.append(r.stdout)
        skipped=[int(x) for x in re.findall(r'PREJOIN_AXIS_PARTIAL skipped=(\d+)',r.stderr)]
        print(json.dumps(dict(file=f.name,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),enabled=enabled,count=r.stdout,skipped=sum(skipped))))
    if results[0]!=results[1]:raise ValueError('complex result changed: '+f.name)
