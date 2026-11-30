"""Exercise actual new workflow admission shell in isolated Git fixtures."""
import os, pathlib, subprocess, sys, tempfile
def run(*args,cwd=None,env=None,check=True):
    return subprocess.run(args,cwd=cwd,env=env,check=check,text=True,capture_output=True)
def git(p,*args):return run("git",*args,cwd=p).stdout.strip()
def commit(p,msg):
    git(p,"add",".");git(p,"-c","user.name=fixture","-c","user.email=fixture@example.invalid","commit","-qm",msg)
    return git(p,"rev-parse","HEAD")
w=pathlib.Path(sys.argv[1]).read_text()
begin=w.index("          test \"$(tr -d '\\r\\n' < reviewed/tag.txt)")
end=w.index("          mkdir -p \"$RUNNER_TEMP/unpacked\"",begin)
guard="\n".join(line[10:] for line in w[begin:end].splitlines())+"\n"
assert "HEAD:docs" in guard and "base-docs-tree.txt" in guard
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp);pages=p/"pages";pages.mkdir()
    git(pages,"init","-q");(pages/"docs").mkdir();(pages/"playground").mkdir()
    (pages/"docs/index.html").write_text("old docs")
    (pages/"playground/index.html").write_text("old playground")
    base=commit(pages,"base")
    docs=git(pages,"rev-parse","HEAD:docs")
    rev=p/"reviewed";rev.mkdir()
    for n,v in {"tag.txt":"v0.18.0","source-sha.txt":"a"*40,"base-sha.txt":base,"base-docs-tree.txt":docs}.items():(rev/n).write_text(v+"\n")
    env={**os.environ,"TAG":"v0.18.0","SOURCE_SHA":"a"*40,"BASE_SHA":base,"BASE_DOCS_TREE":docs}
    def check(label,expected):
        r=run("bash","-euo","pipefail","-c",guard,cwd=p,env=env,check=False)
        assert (r.returncode==0)==expected,(label,r.returncode,r.stdout,r.stderr)
        print("DOCS_SUBTREE_GUARD_PASS",label,flush=True)
    check("unchanged_head",True)
    (pages/"playground/index.html").write_text("new playground");commit(pages,"unrelated publication")
    check("unrelated_playground_update",True)
    (rev/"base-docs-tree.txt").write_text("f"*40+"\n")
    check("tampered_artifact_tree",False)
    (rev/"base-docs-tree.txt").write_text(docs+"\n")
    (pages/"docs/index.html").write_text("concurrent docs edit");commit(pages,"docs update")
    check("concurrent_docs_update",False)
    git(pages,"reset","--hard","HEAD~1")
    (pages/"docs/v0.18.0").mkdir();(pages/"docs/v0.18.0/index.html").write_text("already published")
    # Exercise immutable version check independently of the tree comparison.
    check("existing_immutable_version",False)
print("DOCS_SUBTREE_GUARD_TESTS_PASS 5",flush=True)
