# ImpactLens

ImpactLens estimates which Python tests and code may be affected by a change, and explains the change's risk.

## What it does

- Builds a symbol-level dependency graph and traces likely impact from changed code.
- Selects tests using dependency links, matching source/test names, and Git co-change history.
- Produces a Markdown or JSON impact report with confidence and blind spots.
- Scores change risk from impact, test selection, history, and risk-sensitive paths.

## Proxy evaluation

The selector is evaluated by comparing its selected test files with test files changed in each commit.

## Results

| Repository | Commits | Recall | Reach | Random baseline (recall) |
|---|---:|---:|---:|---:|
| Click | 17 | 88% | 45% | 45% |
| Flask | 23 | 90% | 52% | 52% |
| Requests | 11 | 100% | 31% | 31% |

Recall = share of the test files edited in a commit that the selector picked. Reach = share of the repo's test files the selector picked. Selecting tests at random gives expected recall equal to reach, so recall well above reach indicates real signal.

Proxy evaluation on 51 commits across 3 Python repos: recall is overlap with tests edited in the same commit, not actual test failures; the selector rules were tuned partly on Click.

## Quick start

Requires Python 3.10 or newer and Git. From this project directory:

Use a full clone (not git clone --depth): co-change mining needs history.

```shell
python -m venv .venv
```

Activate the environment (`.venv\Scripts\activate` on Windows, or `source .venv/bin/activate` on macOS/Linux), then install and run:

```shell
python -m pip install -e .
impactlens analyze --repo ../click --base main --head HEAD
```

Replace `../click` and the refs with a local Git repository and the base/head revisions you want to compare. Use `--format json` for JSON output.

## GitHub Action

The workflow in `.github/workflows/impactlens.yml` runs on `pull_request`, installs the package, runs `impactlens analyze`, and posts or updates one PR comment.

Runs only for PRs from branches in the same repository (fork PRs are skipped).

![ImpactLens PR comment](docs/pr-comment.png)

## How it works

- **Graph:** Parses Python files with `ast`, connects symbols through imports and calls, then reverse-traverses dependencies from changed symbols. Exact links are followed through the configured depth; guessed links are reported as possible impact.
- **Name match:** Looks for conventionally named tests such as `test_module.py` for a changed `module.py`.
- **Co-change:** Mines earlier commits for source/test files changed together, then uses that history to supplement test selection.
- **Risk score:** Combines confirmed and possible impact, whether tests were selected, frequent co-change history, and risk-sensitive paths into an explainable 0–100 score.

## Risk score

The risk score is a transparent heuristic with weights listed in [`impactlens/risk.py`](impactlens/risk.py), not a trained or calibrated model.

## Limitations

- **Python only:** The static dependency graph analyzes Python source; other languages and runtime behavior are not modeled.
- **Name-matched method calls:** Guessed name-matched method-call links are marked "possible" and can be wrong or miss real dependencies.
- **Small samples:** The proxy evaluation uses a limited number of commits and measures test-file overlap, not whether tests actually fail.
- **Fork pull requests:** Fork PRs do not get comments.
- The Action currently installs the repo it runs in, so it is a self-hosted demo; packaging it as a reusable Action is future work.
