import subprocess
from collections import Counter
from pathlib import Path

from changeradar.cli import analyze
from changeradar.cochange import select_tests
from changeradar.diff import git_diff
from changeradar.graph import RepoGraph, Symbol, build_graph
from changeradar.impact import Impact, compute_impact
from changeradar.report import to_markdown
from changeradar.risk import compute_risk

def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)

def write(root, rel, text):
    p = Path(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)

def make_repo(tmp_path):
    r = tmp_path
    sh(r, "git", "init", "-b", "main")
    sh(r, "git", "config", "user.email", "t@t")
    sh(r, "git", "config", "user.name", "t")
    write(r, "app/__init__.py", "")
    write(r, "app/auth.py", "def verify_token(t):\n    return t == 'ok'\n")
    write(r, "app/api.py",
          "from app.auth import verify_token\n\n"
          "def login(t):\n    return verify_token(t)\n\n"
          "def unrelated():\n    return 1\n")
    write(r, "app/service.py",
          "from app import api\n\nclass Svc:\n    def run(self, t):\n        return api.login(t)\n")
    write(r, "tests/test_api.py",
          "from app.api import login\n\ndef test_login():\n    assert login('ok')\n")
    sh(r, "git", "add", "-A"); sh(r, "git", "commit", "-m", "base")
    sh(r, "git", "checkout", "-b", "feat")
    write(r, "app/auth.py", "def verify_token(t):\n    return t in ('ok', 'admin')\n")
    sh(r, "git", "commit", "-am", "change auth")
    return r

def test_blast_radius(tmp_path):
    r = make_repo(tmp_path)
    imp = analyze(str(r), "main", "feat", depth=3)
    assert imp.changed == ["app.auth:verify_token"]
    assert imp.impacted["app.api:login"] == 1
    assert imp.impacted["app.service:Svc.run"] == 2
    assert "app.api:unrelated" not in imp.impacted
    assert imp.tests == ["tests/test_api.py"]

def test_git_diff_decodes_utf8(tmp_path):
    r = tmp_path
    sh(r, "git", "init", "-b", "main")
    sh(r, "git", "config", "user.email", "t@t")
    sh(r, "git", "config", "user.name", "t")
    source = Path(r, "app.py")
    source.write_text("value = '🌍'\n", encoding="utf-8")
    sh(r, "git", "add", "app.py")
    sh(r, "git", "commit", "-m", "base")
    source.write_text("value = '🌍!'\n", encoding="utf-8")
    sh(r, "git", "commit", "-am", "change")

    diff = git_diff(str(r), "HEAD~1", "HEAD")

    assert "value = '🌍!'" in diff

def test_heuristic_impacts_do_not_chain(tmp_path):
    rg = RepoGraph()
    exact_symbols = [
        "pkg:changed",
        "pkg:exact_direct",
        "pkg:exact_two",
        "pkg:possible_direct",
        "pkg:possible_chain",
        "pkg:possible_at_depth_two",
        "pkg:past_depth",
    ]
    for i, qname in enumerate(exact_symbols):
        rg.graph.add_node(qname)
        rg.symbols[qname] = Symbol(qname, "pkg", f"pkg/{i}.py", 1, 10, "function")

    rg.graph.add_edge("pkg:exact_direct", "pkg:changed", confidence="exact")
    rg.graph.add_edge("pkg:exact_two", "pkg:exact_direct", confidence="exact")
    rg.graph.add_edge("pkg:possible_direct", "pkg:changed", confidence="heuristic")
    rg.graph.add_edge("pkg:possible_chain", "pkg:possible_direct", confidence="exact")
    rg.graph.add_edge("pkg:possible_at_depth_two", "pkg:exact_direct", confidence="heuristic")
    rg.graph.add_edge("pkg:past_depth", "pkg:exact_two", confidence="heuristic")

    impact = compute_impact(rg, {"pkg:changed"}, [], [], depth=2)

    assert impact.impacted == {
        "pkg:exact_direct": 1,
        "pkg:exact_two": 2,
        "pkg:possible_direct": 1,
        "pkg:possible_at_depth_two": 2,
    }
    assert impact.heuristic_only == {
        "pkg:possible_direct",
        "pkg:possible_at_depth_two",
    }
    assert "pkg:possible_chain" not in impact.impacted
    assert "pkg:past_depth" not in impact.impacted
    assert "(2 confirmed, 2 possible)" in to_markdown(impact)

def test_ambiguous_method_guesses_require_module_visibility(tmp_path):
    write(tmp_path, "a.py", "class A:\n    def invoke(self):\n        pass\n\n    def unique(self):\n        pass\n")
    write(tmp_path, "b.py", "class B:\n    def invoke(self):\n        pass\n")
    write(tmp_path, "caller.py",
          "def ambiguous(value):\n    value.invoke()\n\n"
          "def unique(value):\n    value.unique()\n")
    write(tmp_path, "visible.py",
          "from a import A\n\n"
          "def visible(value):\n    value.invoke()\n")

    graph = build_graph(tmp_path).graph

    assert not graph.has_edge("caller:ambiguous", "a:A.invoke")
    assert not graph.has_edge("caller:ambiguous", "b:B.invoke")
    assert graph.has_edge("caller:unique", "a:A.unique")
    assert graph.has_edge("visible:visible", "a:A.invoke")
    assert not graph.has_edge("visible:visible", "b:B.invoke")

def test_select_tests_prefers_graph_and_name_before_cochange():
    assert select_tests(
        {"tests/test_graph.py"},
        {"tests/test_graph.py", "tests/test_name.py"},
        {"tests/test_cochange.py"},
    ) == ["tests/test_graph.py", "tests/test_name.py", "tests/test_cochange.py"]
    assert select_tests(
        {"tests/test_graph_a.py", "tests/test_graph_b.py", "tests/test_graph_c.py"},
        {"tests/test_name.py"},
        {"tests/test_cochange.py"},
    ) == [
        "tests/test_graph_a.py",
        "tests/test_graph_b.py",
        "tests/test_graph_c.py",
        "tests/test_name.py",
    ]
    assert select_tests(
        set(),
        set(),
        {"tests/test_fallback_b.py", "tests/test_fallback_a.py"},
    ) == ["tests/test_fallback_a.py", "tests/test_fallback_b.py"]

def test_risk_score_high_and_low_changes():
    possible = {f"pkg:possible_{i}" for i in range(43)}
    high_impact = Impact(
        changed=["pkg:auth.change"],
        impacted={"pkg:confirmed": 1, **{name: 2 for name in possible}},
        heuristic_only=possible,
        files=["src/auth.py"],
        tests=[],
    )
    high_score, high_reasons = compute_risk(
        high_impact,
        {"src/auth.py": Counter({"tests/test_auth.py": 3})},
        ["src/auth.py"],
    )
    high_impact.risk_score = high_score
    high_impact.risk_reasons = high_reasons
    assert high_score >= 70
    assert 2 <= len(high_reasons) <= 4
    assert "**Risk:** 100/100 — High" in to_markdown(high_impact)

    low_impact = Impact(
        changed=["pkg:feature.change"],
        impacted={},
        heuristic_only=set(),
        files=[],
        tests=["tests/test_feature.py"],
    )
    low_score, _ = compute_risk(low_impact, {}, ["src/feature.py"])
    assert low_score < high_score
