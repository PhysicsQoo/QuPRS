"""Verify a main PR's exact engineering checkout before retaining recipe bytes.
The required workflow tests the head only when its tree is identical to GitHub's
merge candidate and the event base is already an ancestor. No gate is skipped.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess

from produce_release_seal import RECIPE
from release_evidence import canonical, require


def git(*args, root=Path('.')):
    return subprocess.check_output(['git', '-C', str(root), *args])


def rev(root, name):
    return git('rev-parse', name, root=root).decode().strip()


def verify_checkout(root, event, event_sha, head, base='', head_ref='', head_repo=''):
    require(event in ('pull_request','workflow_dispatch'), 'unexpected Release-Ready event')
    require(all(re.fullmatch(r'[a-f0-9]{40}', v) for v in (event_sha,head)), 'promotion revision identity')
    require(rev(root,'HEAD') == event_sha, 'event checkout mismatch')
    if event == 'pull_request':
        require(head_ref == 'dev' and head_repo == 'PhysicsQoo/QuPRS'
                and re.fullmatch(r'[a-f0-9]{40}', base), 'promotion must be same-repo dev')
        require(subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',base,head]).returncode == 0,
                'promotion base is not ancestor of engineering head')
        require(rev(root,event_sha+'^{tree}') == rev(root,head+'^{tree}'), 'promotion merge tree differs from engineering head')
        if event_sha != head:
            parents = git('show','-s','--format=%P',event_sha,root=root).decode().split()
            require(parents == [base,head], 'promotion merge parents mismatch')
    else:
        require(head == event_sha and not base, 'manual checkout mismatch')
    return head


def retain_recipe(root, head, output):
    output.mkdir(parents=True, exist_ok=False)
    for path in sorted(RECIPE):
        data = git('show',head+':'+path,root=root)
        target = output/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    head=verify_checkout(Path('.'),os.environ['GITHUB_EVENT_NAME'],os.environ['GITHUB_SHA'],
                         os.environ['PROMOTION_HEAD'],os.environ['PROMOTION_BASE'],
                         os.environ['PROMOTION_HEAD_REF'],os.environ['PROMOTION_HEAD_REPO'])
    retain_recipe(Path('.'),head,a.output)
    proof = dict(schema=1,status='PROMOTION_CHECKOUT_VERIFIED_ONLY',event=os.environ['GITHUB_EVENT_NAME'],
                 event_sha=os.environ['GITHUB_SHA'],revision=head,tree=rev(Path('.'),head+'^{tree}'),
                 base=os.environ['PROMOTION_BASE'])
    (a.output/'promotion-checkout.json').write_bytes(canonical(proof)+b'\n')
    print('RELEASE_PROMOTION_CHECKOUT_PASS',head,'tracked_recipe_files',len(RECIPE),flush=True)


if __name__=='__main__':
    main()
