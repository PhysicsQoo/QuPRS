"""One fixed CNF per run. Keep counts/timeout and diagnostics separate from timing."""
import argparse, hashlib, json, os, re, subprocess
from decimal import Decimal, localcontext
from pathlib import Path

P = argparse.ArgumentParser()
P.add_argument("binary", type=Path)
P.add_argument("gpmc", type=Path)
P.add_argument("cnf", type=Path)
P.add_argument("--res", type=Path)
P.add_argument("--digits", type=int, default=30)
P.add_argument("--normalization-power", type=int, required=True)
a = P.parse_args()
env = {k:v for k,v in os.environ.items() if not k.startswith("RAWMOCS_RESEARCH_")}
def invoke(args):
    try:
        r = subprocess.run([str(x) for x in args], text=True, capture_output=True, timeout=6, env=env)
        return dict(rc=r.returncode, stdout=r.stdout, stderr=r.stderr)
    except subprocess.TimeoutExpired as ex:
        return dict(rc=124,stdout=(ex.stdout or b"").decode(),stderr=(ex.stderr or b"").decode())
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def parsed(out, solver):
    if out["rc"]: return None
    if solver == "raw":
        m = re.search(r"^sat=(\w+) re=(\S+) im=(\S+) elapsed_ns=", out["stdout"], re.M)
        sat, re_, im_ = m.groups()
        return sat, re_, im_
    m = re.search(r"^c s exact double prec-sci (.+)$", out["stdout"], re.M)
    val = m[1].strip()
    num = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"; pair = re.fullmatch(rf"({num})((?=[+-]){num})i", val)
    return None, *(pair.groups() if pair else ("0",val[:-1]) if val.endswith("i") else (val,"0"))

legacy = invoke([a.binary.resolve(), "legacy", a.cnf, a.digits])
once = invoke([a.binary.resolve(), "once", a.cnf, a.digits])
gpmc = invoke([a.gpmc.resolve(),"-mode=1",f"-prec={a.digits}",a.cnf])
lc,oc,gc=(parsed(legacy,"raw"),parsed(once,"raw"),parsed(gpmc,"gpmc"))
with localcontext() as c:
    c.prec = max(100, 2*a.digits)
    z = Decimal(2)**a.normalization_power
    dist = lambda x,y:(x*x+y*y).sqrt()
    gap = None
    amps = {}
    for k,v in (("legacy",lc),("once",oc),("gpmc",gc)):
        if v:
            x,y=map(Decimal,v[1:])
            amps[k]=dict(re=str(x/z),im=str(y/z),abs=str(dist(x,y)/z))
    if oc and gc:
        x,y=map(Decimal,oc[1:]); u,v=map(Decimal,gc[1:])
        ng=dist(u,v)
        gap = dict(normalized=str(dist(x-u,y-v)/z), relative=str(dist(x-u,y-v)/ng) if ng else None)
    print(json.dumps(dict(cnf=a.cnf.name, sha256=digest(a.cnf), residual_sha256=digest(a.res) if a.res else None, digits=a.digits,
        normalization_power=a.normalization_power, bittext_equal=(lc==oc) if lc and oc else None,
        amplitudes=amps, gpmc_gap=gap, legacy=legacy, once=once, gpmc=gpmc)))
if lc is not None and oc is not None and lc!=oc:
    raise SystemExit("count changed")
