"""Parse a unified diff (git diff -U0) and map changed lines to symbols."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

from .graph import RepoGraph, Symbol

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

@dataclass
class FileChange:
    path: str
    ranges: list[tuple[int, int]] = field(default_factory=list)  # new-file line ranges
    deleted: bool = False
    added: bool = False
    lines_added: int = 0
    lines_deleted: int = 0

def git_diff(repo: str, base: str, head: str) -> str:
    return subprocess.run(
        ["git", "-C", repo, "diff", "-U0", "--no-color", f"{base}...{head}"],
        check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout

def parse_diff(text: str) -> list[FileChange]:
    changes: list[FileChange] = []
    cur: FileChange | None = None
    for line in text.splitlines():
        if line.startswith("diff --git"):
            cur = None
        elif line.startswith("--- "):
            old = line[4:]
            pending_added = old == "/dev/null"
        elif line.startswith("+++ "):
            new = line[4:]
            if new == "/dev/null":
                path = old[2:] if old.startswith("a/") else old
                cur = FileChange(path, deleted=True)
            else:
                path = new[2:] if new.startswith("b/") else new
                cur = FileChange(path, added=pending_added)
            changes.append(cur)
        elif cur and (m := _HUNK.match(line)):
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            # count == 0 -> pure deletion: anchor on the line at/after the gap
            cur.ranges.append((start, start + max(count, 1) - 1))
        elif cur and line.startswith("+") and not line.startswith("+++"):
            cur.lines_added += 1
        elif cur and line.startswith("-") and not line.startswith("---"):
            cur.lines_deleted += 1
    return changes

def changed_symbols(rg: RepoGraph, changes: list[FileChange]) -> tuple[set[str], list[str]]:
    """Return (changed symbol qnames, non-python/unmapped changed files)."""
    out: set[str] = set()
    other: list[str] = []
    for ch in changes:
        if not ch.path.endswith(".py"):
            other.append(ch.path)
            continue
        syms = rg.symbols_in_file(ch.path)
        if not syms:
            if not ch.deleted:
                other.append(ch.path)
            continue
        for lo, hi in ch.ranges:
            hit = _innermost(syms, lo, hi)
            out.update(hit)
    return out, other

def _innermost(syms: list[Symbol], lo: int, hi: int) -> set[str]:
    hits: set[str] = set()
    non_module = [s for s in syms if s.kind != "module"]
    for line in range(lo, hi + 1):
        cands = [s for s in non_module if s.start <= line <= s.end]
        if cands:
            hits.add(min(cands, key=lambda s: s.end - s.start).qname)
        else:
            mod = next(s for s in syms if s.kind == "module")
            hits.add(mod.qname)
    return hits
