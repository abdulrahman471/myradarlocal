from __future__ import annotations

import argparse
import sys

from .cochange import is_test, mine, name_match, predict, select_tests
from .diff import changed_symbols, git_diff, parse_diff
from .graph import build_graph
from .impact import compute_impact
from .report import to_json, to_markdown
from .risk import compute_risk

def analyze(repo: str, base: str, head: str, depth: int = 3):
    rg = build_graph(repo)
    changes = parse_diff(git_diff(repo, base, head))
    changed, other = changed_symbols(rg, changes)
    imp = compute_impact(rg, changed, other, changes, depth)
    changed_files = [c.path for c in changes if not is_test(c.path)]
    source_files = [path for path in changed_files if path.endswith(".py")]
    all_tests = [path for path in rg.file_to_module if is_test(path)]
    graph_tests = set(imp.tests)
    name_tests = set().union(*(name_match(path, all_tests) for path in source_files))
    cochange = mine(repo, base) if source_files else {}
    cochange_tests = set()
    if not graph_tests and not name_tests and source_files:
        cochange_tests = predict(cochange, source_files)
    imp.tests = select_tests(graph_tests, name_tests, cochange_tests)
    imp.risk_score, imp.risk_reasons = compute_risk(imp, cochange, changed_files)
    return imp

def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="changeradar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analyze a diff between two refs")
    a.add_argument("--repo", default=".")
    a.add_argument("--base", default="main")
    a.add_argument("--head", default="HEAD")
    a.add_argument("--depth", type=int, default=3)
    a.add_argument("--format", choices=["md", "json"], default="md")
    args = ap.parse_args(argv)
    imp = analyze(args.repo, args.base, args.head, args.depth)
    print(to_markdown(imp) if args.format == "md" else to_json(imp))
    return 0

if __name__ == "__main__":
    sys.exit(main())
