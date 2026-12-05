"""Build a symbol-level dependency graph of a Python repo using the stdlib `ast`.

Nodes   : "module:Class.method", "module:func", "module:Class", "module:<module>"
Edges   : caller -> callee, with attrs:
            kind       = "call" | "import"
            confidence = "exact" | "heuristic"
We also record dynamic-dispatch sites (getattr, importlib, eval...) so reports can disclose blind spots.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__",
             "build", "dist", ".tox", ".mypy_cache", "site-packages"}
HEURISTIC_FANOUT_LIMIT = 5  # skip name-only matching for very common method names

@dataclass
class Symbol:
    qname: str          # "pkg.mod:Class.method"
    module: str
    file: str           # repo-relative posix path
    start: int
    end: int
    kind: str           # function | class | module

@dataclass
class RepoGraph:
    graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    symbols: dict[str, Symbol] = field(default_factory=dict)
    file_to_module: dict[str, str] = field(default_factory=dict)
    dynamic_markers: dict[str, int] = field(default_factory=dict)  # file -> count of dynamic-dispatch sites
    parse_errors: list[str] = field(default_factory=list)

    def symbols_in_file(self, file: str) -> list[Symbol]:
        return [s for s in self.symbols.values() if s.file == file]

def _module_name(root: Path, path: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if len(parts) > 1 and parts[0] in ("src", "lib"):
        parts = parts[1:]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__root__"

def _iter_py_files(root: Path):
    for p in root.rglob("*.py"):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p

def _resolve_relative(module: str, is_pkg: bool, level: int, name: str | None) -> str:
    base = module.split(".")
    if not is_pkg:
        base = base[:-1]
    if level > 1:
        base = base[: len(base) - (level - 1)]
    if name:
        base = base + name.split(".")
    return ".".join(base)

class _Collector(ast.NodeVisitor):
    """Collect definitions + raw call sites for one file."""

    def __init__(self, module: str, file: str):
        self.module, self.file = module, file
        self.defs: list[Symbol] = []
        self.calls: list[tuple[str, ast.Call]] = []  # (owner qname, call node)
        self._owner = [f"{module}:<module>"]
        self._class: list[str] = []

    def _q(self, name: str) -> str:
        prefix = ".".join(self._class)
        return f"{self.module}:{prefix + '.' if prefix else ''}{name}"

    def visit_ClassDef(self, node):
        q = self._q(node.name)
        self.defs.append(Symbol(q, self.module, self.file, node.lineno, node.end_lineno, "class"))
        self._owner.append(q)
        self._class.append(node.name)
        self.generic_visit(node)
        self._class.pop()
        self._owner.pop()

    def _func(self, node):
        q = self._q(node.name)
        self.defs.append(Symbol(q, self.module, self.file, node.lineno, node.end_lineno, "function"))
        self._owner.append(q)
        self.generic_visit(node)
        self._owner.pop()

    visit_FunctionDef = _func
    visit_AsyncFunctionDef = _func

    def visit_Call(self, node):
        self.calls.append((self._owner[-1], node))
        self.generic_visit(node)

_DYNAMIC_NAMES = {"getattr", "eval", "exec", "__import__"}

def _is_dynamic(call: ast.Call) -> bool:
    f = call.func
    if isinstance(f, ast.Name) and f.id in _DYNAMIC_NAMES:
        return True
    return isinstance(f, ast.Attribute) and f.attr in {"import_module", "__import__"}

def build_graph(root: str | Path) -> RepoGraph:
    root = Path(root).resolve()
    rg = RepoGraph()
    g = rg.graph
    parsed: dict[str, tuple[ast.AST, _Collector, bool]] = {}

    # Pass 1: definitions
    for path in _iter_py_files(root):
        rel = path.relative_to(root).as_posix()
        module = _module_name(root, path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError as e:
            rg.parse_errors.append(f"{rel}: {e.msg}")
            continue
        col = _Collector(module, rel)
        col.visit(tree)
        mod_sym = Symbol(f"{module}:<module>", module, rel, 1, 10**9, "module")
        rg.symbols[mod_sym.qname] = mod_sym
        g.add_node(mod_sym.qname)
        for s in col.defs:
            rg.symbols[s.qname] = s
            g.add_node(s.qname)
        rg.file_to_module[rel] = module
        parsed[rel] = (tree, col, path.name == "__init__.py")

    known_modules = {s.module for s in rg.symbols.values()}
    methods_by_name: dict[str, list[str]] = {}
    for q, s in rg.symbols.items():
        if s.kind == "function" and "." in q.split(":", 1)[1]:
            methods_by_name.setdefault(q.rsplit(".", 1)[1], []).append(q)

    # Pass 2: imports + calls
    for rel, (tree, col, is_pkg) in parsed.items():
        module = col.module
        mod_node = f"{module}:<module>"
        alias_mod: dict[str, str] = {}   # local name -> module
        alias_sym: dict[str, str] = {}   # local name -> "module:symbol"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    target = a.name
                    if target in known_modules:
                        alias_mod[a.asname or a.name.split(".")[0]] = target if a.asname else a.name.split(".")[0]
                        g.add_edge(mod_node, f"{target}:<module>", kind="import", confidence="exact")
            elif isinstance(node, ast.ImportFrom):
                base = (_resolve_relative(module, is_pkg, node.level, node.module)
                        if node.level else (node.module or ""))
                for a in node.names:
                    local = a.asname or a.name
                    sym = f"{base}:{a.name}"
                    sub = f"{base}.{a.name}" if base else a.name
                    if sym in rg.symbols:
                        alias_sym[local] = sym
                        g.add_edge(mod_node, sym, kind="import", confidence="exact")
                    elif sub in known_modules:
                        alias_mod[local] = sub
                        g.add_edge(mod_node, f"{sub}:<module>", kind="import", confidence="exact")
                    elif base in known_modules:
                        g.add_edge(mod_node, f"{base}:<module>", kind="import", confidence="exact")

        visible_modules = (set(alias_mod.values())
                           | {s.split(":", 1)[0] for s in alias_sym.values()}
                           | {module})

        for owner, call in col.calls:
            f = call.func
            target = None
            if isinstance(f, ast.Name):
                if f.id in alias_sym:
                    target = alias_sym[f.id]
                elif f"{module}:{f.id}" in rg.symbols:
                    target = f"{module}:{f.id}"
            elif isinstance(f, ast.Attribute):
                if isinstance(f.value, ast.Name):
                    if f.value.id in alias_mod and f"{alias_mod[f.value.id]}:{f.attr}" in rg.symbols:
                        target = f"{alias_mod[f.value.id]}:{f.attr}"
                    elif f.value.id in ("self", "cls") and ":" in owner:
                        cls = owner.split(":", 1)[1].rsplit(".", 1)[0] if "." in owner.split(":", 1)[1] else None
                        cand = f"{module}:{cls}.{f.attr}" if cls else None
                        if cand and cand in rg.symbols:
                            target = cand
                    elif f.value.id in alias_sym:  # Class.method via imported class
                        cand = f"{alias_sym[f.value.id]}.{f.attr}"
                        if cand in rg.symbols:
                            target = cand
                if target is None:
                    cands = methods_by_name.get(f.attr, [])
                    if len(cands) > 1:
                        cands = [c for c in cands if c.split(":", 1)[0] in visible_modules]
                    if 0 < len(cands) <= HEURISTIC_FANOUT_LIMIT:
                        for c in cands:
                            if not g.has_edge(owner, c):
                                g.add_edge(owner, c, kind="call", confidence="heuristic")
                        continue
            if target:
                # calling a class means depending on the class (and its __init__)
                g.add_edge(owner, target, kind="call", confidence="exact")
            if _is_dynamic(call):
                rg.dynamic_markers[rel] = rg.dynamic_markers.get(rel, 0) + 1
    return rg
