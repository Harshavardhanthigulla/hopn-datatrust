"""Role-specific views of a result: each user sees General findings plus their own focus.

The score, deductions and routes stay the same for everyone, because they describe the
file, not the reader. Only findings, rule details and row reasons outside the focus are
removed, and the result says how many were hidden so nobody mistakes "hidden" for "clean".
"""

from __future__ import annotations


def visible(rule_focus: str, viewer_focus: str) -> bool:
    return viewer_focus == "All" or rule_focus in ("General", viewer_focus)


def filter_for_focus(result: dict, focus: str) -> dict:
    """Return a copy of `result` limited to what a user with `focus` may see."""
    codes = result["finding_codes"]
    hidden = {code for code, meta in codes.items() if not visible(meta["focus"], focus)}
    hidden_rules = [r for r in result["rule_results"] if r["code"] in hidden]
    view = {"focus": focus, "hidden_rules": len(hidden_rules),
            "hidden_findings": sum(1 for r in hidden_rules if r["status"] == "failed")}
    if not hidden:
        return {**result, "view": view}

    findings = [f for f in result["findings"] if f["code"] not in hidden]
    rows = []
    for row in result["routing"]["rows"]:
        shown = [reason for reason in row["reasons"] if reason["code"] not in hidden]
        entry = {**row, "reasons": shown}
        if len(shown) < len(row["reasons"]):
            # The route still reflects every rule; say why a row may look stricter than its reasons.
            entry["hidden_reasons"] = len(row["reasons"]) - len(shown)
        rows.append(entry)
    return {
        **result,
        "finding_codes": {c: m for c, m in codes.items() if c not in hidden},
        "reason_codes": {c: t for c, t in result["reason_codes"].items() if c not in hidden},
        "rule_results": [r for r in result["rule_results"] if r["code"] not in hidden],
        "findings": findings,
        "findings_total": result["findings_total"] - view["hidden_findings"],
        "top_issues": findings[:10],
        "routing": {**result["routing"], "rows": rows},
        "view": view,
    }
