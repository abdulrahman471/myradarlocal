import subprocess
import sys

from changeradar.cochange import mine, name_match, predict, select_tests
from changeradar.diff import changed_symbols, git_diff, parse_diff
from changeradar.graph import build_graph
from changeradar.impact import compute_impact

repo = sys.argv[1] if len(sys.argv) > 1 else "."
n = int(sys.argv[2]) if len(sys.argv) > 2 else 20


def git(*a):
    return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stdout.strip()


orig = git("rev-parse", "--abbrev-ref", "HEAD")
if orig == "HEAD":
    orig = git("rev-parse", "HEAD")

VARIANTS = ["graph", "graph+name", "graph+name+cochange", "cochange only", "final selector"]
rows = []
try:
    for sha in git("rev-list", "--first-parent", f"-n{n}", "HEAD").split():
        try:
            files = git("diff", "--name-only", f"{sha}~1", sha).splitlines()
        except subprocess.CalledProcessError:
            continue
        py = [f for f in files if f.endswith(".py")]
        tests = {f for f in py if f.startswith("tests/")}
        src = [f for f in py if not f.startswith("tests/")]
        if not tests or not src:
            continue
        git("checkout", "-q", sha)
        all_tests = [f for f in git("ls-files").splitlines()
                     if f.startswith("tests/") and f.endswith(".py")]
        total = len(all_tests)
        rg = build_graph(repo)
        changes = [c for c in parse_diff(git_diff(repo, f"{sha}~1", sha))
                   if not c.path.startswith("tests/")]
        changed, other = changed_symbols(rg, changes)
        imp = compute_impact(rg, changed, other, changes, depth=2)
        g = set(imp.tests)
        nm = set().union(*[name_match(s, all_tests) for s in src])
        co = predict(mine(repo, f"{sha}~1"), src)
        final = set(select_tests(g, nm, co))
        sets = [g, g | nm, g | nm | co, co, final]
        rows.append((sha[:7], len(tests), total, [(len(tests & s), len(s)) for s in sets]))
finally:
    git("checkout", "-q", orig)

print("commit   tests_changed total | hit/reached per variant: " + " | ".join(VARIANTS))
for sha, tc, total, res in rows:
    print(f"{sha:8} {tc:13} {total:5} | " + " | ".join(f"{h}/{r}" for h, r in res))

if rows:
    print(f"\ncommits used: {len(rows)}")
    print(f"{'variant':22} {'avg recall':>10} {'avg reach':>10} {'any hit':>8}")
    for i, name in enumerate(VARIANTS):
        rec = sum(r[3][i][0] / r[1] for r in rows) / len(rows)
        reach = sum(r[3][i][1] / r[2] for r in rows if r[2]) / len(rows)
        anyh = sum(1 for r in rows if r[3][i][0] > 0)
        print(f"{name:22} {rec:10.0%} {reach:10.0%} {anyh:5}/{len(rows)}")
