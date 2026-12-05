# ImpactLens

ImpactLens estimates which Python tests and code may be affected by a change, and explains the change's risk.

## What it does

- Builds a symbol-level dependency graph and traces likely impact from changed code.
- Selects tests using dependency links, matching source/test names, and Git co-change history.
- Produces a Markdown or JSON impact report with confidence and blind spots.
- Scores change risk from impact, test selection, history, and risk-sensitive paths.

## Proxy evaluation

| Repository | Recall | Reach |
|---|---:|---:|
| Click | 88% | 45% |
| Flask | 90% | 52% |
| Requests | 100% | 31% |

Proxy evaluation: recall is overlap with tests edited in the same commit, not actual test failures.

## Quick start

Requires Python 3.10 or newer and Git. From this project directory:

```shell
python -m venv .venv
```

Activate the environment (`.venv\Scripts\activate` on Windows, or `source .venv/bin/activate` on macOS/Linux), then install and run:

```shell
python -m pip install -e .
impactlens analyze --repo ../click --base main --head HEAD
```

Replace `../click` and the refs with a local Git repository and the base/head revisions you want to compare. Use `--format json` for JSON output.

## How it works

- **Graph:** Parses Python files with `ast`, connects symbols through imports and calls, then reverse-traverses dependencies from changed symbols. Exact links are followed through the configured depth; guessed links are reported as possible impact.
- **Name match:** Looks for conventionally named tests such as `test_module.py` for a changed `module.py`.
- **Co-change:** Mines earlier commits for source/test files changed together, then uses that history to supplement test selection.
- **Risk score:** Combines confirmed and possible impact, whether tests were selected, frequent co-change history, and risk-sensitive paths into an explainable 0–100 score.

## Limitations

- **Python only:** The static dependency graph analyzes Python source; other languages and runtime behavior are not modeled.
- **Guessed links:** Name-based and heuristic links can be wrong or miss real dependencies. Dynamic dispatch, re-exports, and runtime-only coupling may be invisible.
- **Small samples:** The proxy evaluations use a limited number of commits and measure test-file overlap, not whether tests actually fail.
