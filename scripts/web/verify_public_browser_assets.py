#!/usr/bin/env python3
"""Verify all public versioned site bytes, anonymously, before alias promotion."""
import concurrent.futures
import hashlib
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def verify(site,base,revision,label='browser'):
    if not base.startswith("https://"):raise ValueError("HTTPS required")
    files={}
    for p in site.rglob("*"):
        if p.is_symlink():raise ValueError("site symlink")
        if p.is_file():files[p.relative_to(site).as_posix()]=sha(p)
    if (site/"source-sha.txt").read_text().strip()!=revision:raise ValueError("source marker")
    def remote(n,expected):
        url=base.rstrip("/")+"/"+urllib.parse.quote(n,safe="/")+"?verify="+revision
        for attempt in range(3):
            try:
                req=urllib.request.Request(url,headers={"User-Agent":"QuPRS stable source admission","Cache-Control":"no-cache"})
                with urllib.request.urlopen(req,timeout=45) as f:
                    if f.status!=200 or not f.geturl().startswith("https://"):raise ValueError("HTTP identity "+n)
                    h=hashlib.sha256();count=0
                    while chunk:=f.read(1024*1024):
                        count+=len(chunk)
                        if count>128*1024**2:raise ValueError("asset size "+n)
                        h.update(chunk)
                if h.hexdigest()!=expected:raise ValueError("public digest "+n)
                return
            except urllib.error.HTTPError as exc:
                if attempt==2 or exc.code not in (429,502,503,504):raise
                time.sleep(2**attempt)
    remote("source-sha.txt",files["source-sha.txt"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures={pool.submit(remote,n,h):n for n,h in files.items()}
        for f in concurrent.futures.as_completed(futures):
            try:f.result()
            except Exception as exc:raise ValueError("public asset "+futures[f]) from exc
    remote("source-sha.txt",files["source-sha.txt"])
    print(f"PUBLIC_STABLE_{label.upper()}_ALL_BYTES_PASS",len(files),flush=True)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site",type=Path)
    parser.add_argument("url")
    parser.add_argument("revision")
    parser.add_argument("--label",choices=["browser","docs"],default="browser")
    args=parser.parse_args()
    verify(args.site.resolve(),args.url,args.revision,args.label)
