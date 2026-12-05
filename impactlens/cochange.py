"""Mine git history for source->test co-change.

Only commits strictly BEFORE `until` are read, so an evaluation on a commit
never sees that commit's own answer (no leakage).
"""
from __future__ import annotations

import subprocess
from collections import Counter
from collections.abc import Iterable


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") or "/tests/" in path or name.startswith("test_")


def mine(repo: str, until: str, max_commits: int = 1000, max_files: int = 30) -> dict[str, Counter]:
    """Return {source_file: Counter({test_file: times changed together})}."""
    out = subprocess.run(
        ["git", "-C", repo, "log", f"-n{max_commits}", "--no-merges",
         "--name-only", "--format=@@%H", until],
        check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout
    co: dict[str, Counter] = {}
    for block in out.split("@@")[1:]:
        lines = [x for x in block.splitlines()[1:] if x.strip()]
        if len(lines) > max_files:      # huge refactors create false links
            continue
        py = [f for f in lines if f.endswith(".py")]
        tests = [f for f in py if is_test(f)]
        srcs = [f for f in py if not is_test(f)]
        for s in srcs:
            for t in tests:
                co.setdefault(s, Counter())[t] += 1
    return co


def predict(co: dict[str, Counter], changed_src_files: list[str], min_count: int = 1) -> set[str]:
    out: set[str] = set()
    for s in changed_src_files:
        for t, n in co.get(s, {}).items():
            if n >= min_count:
                out.add(t)
    return out


def name_match(src_file: str, all_tests: list[str]) -> set[str]:
    """termui.py / _termui_impl.py -> tests/test_termui.py"""
    stem = src_file.rsplit("/", 1)[-1].removesuffix(".py").lstrip("_")
    stem = stem.removesuffix("_impl")
    want = f"test_{stem}.py"
    return {t for t in all_tests if t.rsplit("/", 1)[-1] == want}


def select_tests(
    graph_tests: Iterable[str],
    name_tests: Iterable[str],
    cochange_tests: Iterable[str],
) -> list[str]:
    """Prefer graph and name predictions; supplement small lists with co-change."""
    graph = set(graph_tests)
    names = set(name_tests) - graph
    selected = sorted(graph) + sorted(names)
    if len(selected) <= 2:
        selected.extend(sorted(set(cochange_tests) - graph - names))
    return selected
