#!/usr/bin/env python3
"""Compare complete E2E receipt pairs, including ordered witnesses when captured."""
import json
import re
import sys
from pathlib import Path

rows = [r for r in map(json.loads, Path(sys.argv[1]).read_text().splitlines()) if 'case' in r]
pairs = {}
for row in rows:
    key = row['case'], row['round']
    pair = pairs.setdefault(key, {})
    assert row['arm'] not in pair
    pair[row['arm']] = row
assert pairs
patterns = [r'^E2E_METRIC count=.*', r'^E2E_METRIC residual=.*', r'^E2E_METRIC cnf_sha256=.*',
            r'^ORDER_WITNESS .*', r'^PLAN_WITNESS .*']
for (case, round_), pair in pairs.items():
    a, b = pair['baseline'], pair['hard-unit']
    assert a['rc'] == b['rc'] == 0 and a['stdout'] == b['stdout'], (case, round_)
    for row in (a, b):
        assert 'rawmocs_route=Prejoin' in row['stderr']
    for j, pattern in enumerate(patterns):
        vectors = [re.findall(pattern, row['stderr'], re.M) for row in (a, b)]
        assert vectors[0] == vectors[1] and (vectors[0] or j >= 3 and round_ != 2), (case, round_, j)
    if round_ == 2:
        n = int(re.search(r'rational_identity_calls_skipped=(\d+)', b['stderr'])[1])
        assert n > 0
        print(f'{case}: {n} skipped exact identity calls')
print(f'{len(pairs)} complete matching pairs')
