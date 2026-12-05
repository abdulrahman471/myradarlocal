from __future__ import annotations

from collections.abc import Mapping

from .cochange import is_test
from .impact import Impact

_FREQUENT_COCHANGE_THRESHOLD = 3


def _is_risk_sensitive(path: str) -> bool:
    normalized = path.replace("\\", "/").lower()
    parts = normalized.split("/")
    name = parts[-1]
    return (
        any(token in normalized for token in ("config", "auth", "security", "public_api"))
        or "cli" in parts
        or name in {"cli.py", "__main__.py", "api.py", "__init__.py",
                    "pyproject.toml", "setup.py", "setup.cfg", "tox.ini"}
        or name.endswith((".yaml", ".yml", ".ini", ".cfg"))
    )


def _file_list(files: list[str]) -> str:
    shown = files[:2]
    summary = ", ".join(f"`{path}`" for path in shown)
    if len(files) > len(shown):
        summary += f", and {len(files) - len(shown)} more"
    return summary


def compute_risk(
    impact: Impact,
    cochange: Mapping[str, Mapping[str, int]],
    changed_files: list[str],
) -> tuple[int, list[str]]:
    source_files = sorted({path for path in changed_files if not is_test(path)})
    score = 0
    reasons: list[str] = []

    confirmed = max(0, len(impact.impacted) - len(impact.heuristic_only))
    possible = len(impact.heuristic_only)
    if confirmed:
        score += 30
        reasons.append(f"{confirmed} confirmed impacted symbols (+30)")
    else:
        reasons.append("No confirmed impacted symbols")

    if possible >= 50:
        possible_points = 30
    elif possible >= 11:
        possible_points = 20
    elif possible:
        possible_points = 10
    else:
        possible_points = 0
    score += possible_points
    if possible:
        reasons.append(f"{possible} possible impacted symbols (+{possible_points})")
    else:
        reasons.append("No possible impacted symbols")

    if source_files and not impact.tests:
        score += 25
        reasons.append(f"No selected tests for {len(source_files)} changed file(s) (+25)")
    elif impact.tests:
        reasons.append(f"{len(impact.tests)} selected test(s)")
    else:
        reasons.append("No changed source files")

    frequent = [
        path for path in source_files
        if max(cochange.get(path, {}).values(), default=0) >= _FREQUENT_COCHANGE_THRESHOLD
    ]
    sensitive = [path for path in source_files if _is_risk_sensitive(path)]
    if frequent:
        score += 10
    if sensitive:
        score += 15
    if frequent and sensitive:
        reasons.append(
            f"Frequent history (+10) and risk-sensitive paths (+15): "
            f"{_file_list(sorted(set(frequent) | set(sensitive)))}"
        )
    elif frequent:
        reasons.append(f"Frequently co-changed files (+10): {_file_list(frequent)}")
    elif sensitive:
        reasons.append(f"Risk-sensitive paths (+15): {_file_list(sensitive)}")

    return min(score, 100), reasons
