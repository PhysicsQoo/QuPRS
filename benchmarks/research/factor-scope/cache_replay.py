"""Fixed-CNF correctness replay; never use shadow timing for comparisons."""
import argparse, hashlib, json, os, subprocess
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('binary', type=Path)
p.add_argument('cnfs', type=Path, nargs='+')
a=p.parse_args()
for f in a.cnfs:
    observed=[]
    for enabled in (False,True):
        env={k:v for k,v in os.environ.items() if not k.startswith('RAWMOCS_RESEARCH_')}
        if enabled:env.update(RAWMOCS_RESEARCH_CACHE4='1',RAWMOCS_RESEARCH_CACHE_PROBE='1',RAWMOCS_RESEARCH_CACHE_SHADOW='1')
        run=subprocess.run([str(a.binary.resolve()),'prejoin',str(f.resolve())],env=env,text=True,capture_output=True,timeout=6,check=True)
        observed.append(run.stdout)
        print(json.dumps(dict(input=f.name,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
                              cache=enabled, stdout=run.stdout,diagnostics=run.stderr)))
    if observed[0]!=observed[1]:raise RuntimeError(f'complex count changed for {f.name}')
