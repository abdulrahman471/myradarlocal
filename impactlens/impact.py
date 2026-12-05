"""Reverse-traverse the dependency graph to compute blast radius."""
from __future__ import annotations

from dataclasses import dataclass, field

from .diff import FileChange
from .graph import RepoGraph

@dataclass
class Impact:
    changed: list[str]
    impacted: dict[str, int]            # symbol -> depth (1 = direct dependent)
    heuristic_only: set[str]            # impacted symbols reached only via name-matching edges
    files: list[str]
    tests: list[str]
    blind_spots: list[str] = field(default_factory=list)
    risk_score: int | None = None
    risk_reasons: list[str] = field(default_factory=list)

def _is_test_file(path: str) -> bool:
    p = path.lower()
    name = p.rsplit("/", 1)[-1]
    return ("/tests/" in f"/{p}" or "/test/" in f"/{p}" or name.startswith("test_")
            or name.endswith("_test.py") or name == "conftest.py")

def compute_impact(rg: RepoGraph, changed: set[str], other_files: list[str],
                   changes: list[FileChange], depth: int = 3) -> Impact:
    g = rg.graph
    changed_in_g = [c for c in changed if c in g]

    # Tier 1: confirmed. Follow exact edges only, to full depth.
    exact_depth: dict[str, int] = {}
    seen = set(changed_in_g)
    layer = list(changed_in_g)
    for d in range(1, depth + 1):
        nxt = []
        for n in layer:
            for pred in g.predecessors(n):
                if pred not in seen and g.edges[pred, n].get("confidence") == "exact":
                    seen.add(pred)
                    exact_depth[pred] = d
                    nxt.append(pred)
        layer = nxt

    # Tier 2: possible. One guessed hop only, never chained further.
    possible: dict[str, int] = {}
    base_depth = {c: 0 for c in changed_in_g}
    base_depth.update(exact_depth)
    for n, nd in base_depth.items():
        if nd >= depth:
            continue
        for pred in g.predecessors(n):
            if (pred not in seen and pred not in possible
                    and g.edges[pred, n].get("confidence") == "heuristic"):
                possible[pred] = nd + 1

    depth_of = {**exact_depth, **possible}
    heuristic_only = set(possible)
    impacted = {k: v for k, v in depth_of.items() if k not in changed}
    files = sorted({rg.symbols[s].file for s in impacted if s in rg.symbols and not _is_test_file(rg.symbols[s].file)})
    tests = sorted({rg.symbols[s].file for s in impacted if s in rg.symbols and _is_test_file(rg.symbols[s].file)})

    blind: list[str] = []
    for ch in changes:
        if ch.path in rg.dynamic_markers and rg.dynamic_markers[ch.path]:
            blind.append(f"`{ch.path}` uses dynamic dispatch ({rg.dynamic_markers[ch.path]} site(s): getattr/importlib/eval); callers may be missed")
    cfg = [f for f in other_files if f.rsplit(".", 1)[-1].lower() in {"yml", "yaml", "json", "toml", "ini", "cfg", "env", "sql", "tf", "dockerfile"} or f.lower().endswith("dockerfile")]
    if cfg:
        blind.append("Config/schema files changed (" + ", ".join(f"`{c}`" for c in cfg[:5]) + "): code that reads them is not tracked by the static graph")
    if other_files and not cfg:
        blind.append(f"{len(other_files)} non-Python file(s) changed; not analysed")
    if rg.parse_errors:
        blind.append(f"{len(rg.parse_errors)} file(s) failed to parse and were skipped")
    blind.append("Ambiguous method calls without visible imports are not guessed; re-exports may be missed")
    blind.append("Cross-repo consumers and runtime-only coupling are not visible")
    return Impact(sorted(changed), impacted, heuristic_only, files, tests, blind)
