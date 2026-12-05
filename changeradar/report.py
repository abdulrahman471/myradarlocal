from __future__ import annotations

import json

from .impact import Impact
from .risk import compute_risk


def _risk_label(score: int) -> str:
    if score < 40:
        return "Low"
    if score < 70:
        return "Medium"
    return "High"


def _risk_details(imp: Impact) -> tuple[int, list[str]]:
    if imp.risk_score is None:
        return compute_risk(imp, {}, [])
    return imp.risk_score, imp.risk_reasons

def to_markdown(imp: Impact, max_rows: int = 15) -> str:
    out = ["## 📡 ChangeRadar report", ""]
    risk_score, risk_reasons = _risk_details(imp)
    out.append(f"**Risk:** {risk_score}/100 — {_risk_label(risk_score)}")
    out += [f"- {reason}" for reason in risk_reasons]
    out.append("")
    possible = len(imp.heuristic_only)
    out.append(f"**Changed symbols:** {len(imp.changed)}  |  "
               f"**Impacted symbols:** {len(imp.impacted)} ({len(imp.impacted) - possible} confirmed, {possible} possible)  |  "
               f"**Impacted files:** {len(imp.files)}  |  **Tests reached:** {len(imp.tests)}")
    out.append("")
    if imp.changed:
        out += ["### Changed", *[f"- `{c}`" for c in imp.changed[:max_rows]], ""]
    if imp.impacted:
        out += ["### Blast radius", "| Symbol | Depth | Confidence |", "|---|---|---|"]
        rows = sorted(imp.impacted.items(), key=lambda kv: (kv[1], kv[0]))[:max_rows]
        for s, d in rows:
            conf = "heuristic" if s in imp.heuristic_only else "exact"
            out.append(f"| `{s}` | {d} | {conf} |")
        if len(imp.impacted) > max_rows:
            out.append(f"\n_…and {len(imp.impacted) - max_rows} more_")
        out.append("")
    else:
        out += ["_No dependents found in the static graph._", ""]
    if imp.tests:
        out += ["### Tests to run", *[f"- `{t}`" for t in imp.tests], ""]
    else:
        out += ["### Tests to run", "No high-confidence tests selected; review manually.", ""]
    out += ["### What I could not see", *[f"- {b}" for b in imp.blind_spots]]
    return "\n".join(out)

def to_json(imp: Impact) -> str:
    risk_score, risk_reasons = _risk_details(imp)
    return json.dumps({
        "changed": imp.changed,
        "impacted": imp.impacted,
        "heuristic_only": sorted(imp.heuristic_only),
        "files": imp.files,
        "tests": imp.tests,
        "blind_spots": imp.blind_spots,
        "risk": {
            "score": risk_score,
            "label": _risk_label(risk_score),
            "reasons": risk_reasons,
        },
    }, indent=2)
