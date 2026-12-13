"""Rule layers 2 and 3: one test per rule type, severity routing, layer scoring and validation."""

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.quality import analyse, final_score
from app.rules import Rule, RuleSet

SAMPLE = (Path(__file__).resolve().parent.parent / "app" / "sample.csv").read_bytes()
TODAY = date(2026, 12, 11)

# Synthetic supplier-style data. Row numbers below are 1-based data rows.
DATA = b"""supplier_id,country,postcode,currency,amount,invoice_date,iban
S-001,DE,10115,EUR,120.50,2026-12-01,DE89370400440532013000
S-002,DE,1011,EUR,99.00,2026-11-20,DE89370400440532013000
S-003,AT,1010,usd,15.75,2026-10-25,AT611904300234573201
S-004,FR,75001,JPY,-5,2024-01-15,FR1420041010050500013M02606
,DE,80331,EUR,250001,15.13.2026,NOT-AN-IBAN
"""


def rule(check: dict, **meta) -> dict:
    return {"id": meta.pop("id", "r1"), "name": meta.pop("name", "Test rule"), "check": check, **meta}


def run(*rules: dict, layer: str = "Organisation", data: bytes = DATA, **set_fields) -> dict:
    rule_set = {"id": "org", "name": "My organisation", "layer": layer, "rules": list(rules), **set_fields}
    return analyse(data, [rule_set], today=TODAY)


def failing_rows(result: dict, code: str = "org:r1") -> list[int]:
    return sorted(r["row"] for r in result["routing"]["rows"] if any(x["code"] == code for x in r["reasons"]))


def rule_result(result: dict, code: str = "org:r1") -> dict:
    return next(r for r in result["rule_results"] if r["code"] == code)


def finding(result: dict, code: str = "org:r1") -> dict:
    return next(f for f in result["findings"] if f["code"] == code)


def route_of(result: dict, row: int) -> str:
    return next((r["route"] for r in result["routing"]["rows"] if r["row"] == row), "Pass")


# One test per rule type ----------------------------------------------------------------

def test_not_empty():
    result = run(rule({"type": "not_empty", "column": "supplier_id"}))
    assert failing_rows(result) == [5]
    assert rule_result(result)["values_checked"] == 5


def test_allowed_values_is_case_insensitive_by_default():
    result = run(rule({"type": "allowed_values", "column": "currency", "values": ["EUR", "USD"]}))
    assert failing_rows(result) == [4]  # 'usd' is allowed, 'JPY' is not

    strict = run(rule({"type": "allowed_values", "column": "currency", "values": ["EUR", "USD"], "case_sensitive": True}))
    assert failing_rows(strict) == [3, 4]


def test_number_range():
    result = run(rule({"type": "number_range", "column": "amount", "min": 0, "max": 250000}))
    assert failing_rows(result) == [4, 5]  # -5 below, 250001 above
    details = {e["row"]: e["detail"] for e in finding(result)["examples"]}
    assert "below the minimum 0" in details[4] and "above the maximum 250000" in details[5]


def test_max_age_days():
    result = run(rule({"type": "max_age_days", "column": "invoice_date", "days": 365}))
    assert failing_rows(result) == [4, 5]  # 2024-01-15 is too old; 15.13.2026 is not a date
    details = {e["row"]: e["detail"] for e in finding(result)["examples"]}
    assert "days old (limit 365)" in details[4]
    assert "not a date" in details[5]


def test_pattern_must_match_the_whole_value():
    result = run(rule({"type": "pattern", "column": "iban", "pattern": r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}"}))
    assert failing_rows(result) == [5]


def test_conditional_cross_field_rule_de_postcode():
    de_postcode = {"type": "conditional", "if_column": "country", "if_values": ["DE"],
                   "then": {"type": "pattern", "column": "postcode", "pattern": r"\d{5}"}}
    result = run(rule(de_postcode, name="German postcodes have 5 digits"))
    assert failing_rows(result) == [2]  # row 3 is AT with 4 digits, which is fine
    assert rule_result(result)["values_checked"] == 3  # only the DE rows
    assert "country is 'DE', so" in finding(result)["examples"][0]["detail"]


# Behaviour shared by all rules ---------------------------------------------------------

def test_missing_column_is_not_assessed_and_costs_nothing():
    result = run(rule({"type": "not_empty", "column": "vat_number"}))
    assert rule_result(result)["status"] == "not_assessed"
    assert "vat_number" in rule_result(result)["not_assessed_reason"]
    layer_line = result["deductions"][-1]
    assert layer_line["code"] == "ORGANISATION_RULES" and not layer_line["assessed"] and layer_line["points"] == 0


def test_column_names_match_case_insensitively():
    result = run(rule({"type": "not_empty", "column": "Supplier_ID"}))
    assert failing_rows(result) == [5]


@pytest.mark.parametrize("severity, on_critical, expected", [
    ("Critical", "Quarantine", "Quarantine"),
    ("Critical", "Reject", "Reject"),
    ("Warning", "Quarantine", "Pass with flag"),
    ("Info", "Quarantine", "Pass"),
])
def test_severity_decides_the_route(severity, on_critical, expected):
    result = run(rule({"type": "allowed_values", "column": "currency", "values": ["EUR", "USD"]},
                      severity=severity, on_critical=on_critical))
    assert route_of(result, 4) == expected
    found = finding(result)
    assert (found["severity"], found["layer"], found["rule_name"]) == (severity, "Organisation", "Test rule")


def test_only_active_rules_and_rule_sets_run():
    check = {"type": "not_empty", "column": "supplier_id"}
    for status in ("proposed", "inactive", "rejected"):
        result = run(rule(check, status=status))
        assert failing_rows(result) == [] and result["rule_results"] == []
    assert run(rule(check), active=False)["rule_sets"] == []


def test_layer_lines_are_separate_and_weighted():
    critical = rule({"type": "not_empty", "column": "supplier_id"}, id="c", severity="Critical")
    warning = rule({"type": "allowed_values", "column": "currency", "values": ["EUR", "USD"]}, id="w", severity="Warning")
    info = rule({"type": "number_range", "column": "amount", "min": 0}, id="i", severity="Info")
    result = run(critical, warning, info)
    line = next(d for d in result["deductions"] if d["code"] == "ORGANISATION_RULES")
    assert line["layer"] == "Organisation" and "My organisation" in line["check"]
    assert (line["critical"], line["warning"], line["denominator"]) == (1, 1, 15)  # 5 + 5 + 5 values checked
    assert line["rate"] == pytest.approx((1 + 0.5) / 15, abs=1e-4)
    assert line["points"] == 15  # 10% weighted rate is past the 5% full-at, so the cap applies
    assert result["score"] == final_score(result["deductions"])
    assert {d["layer"] for d in result["deductions"]} == {"Base", "Organisation"}


def test_domain_and_organisation_layers_get_their_own_lines():
    check = {"type": "not_empty", "column": "supplier_id"}
    domain = {"id": "supplier", "name": "Supplier pack", "layer": "Domain", "rules": [rule(check)]}
    org = {"id": "org", "name": "My organisation", "layer": "Organisation", "rules": [rule(check, id="r2")]}
    result = analyse(DATA, [domain, org], today=TODAY)
    codes = [d["code"] for d in result["deductions"]]
    assert codes[-2:] == ["DOMAIN_RULES", "ORGANISATION_RULES"]
    assert {f["layer"] for f in result["findings"]} >= {"Domain", "Organisation"}


def test_base_findings_are_tagged_and_sample_score_is_unchanged():
    result = analyse(SAMPLE)
    assert result["score"] == 62.1
    assert result["routing"]["summary"] == {"Pass": 66, "Pass with flag": 18, "Quarantine": 7, "Reject": 4}
    assert all(d["layer"] == "Base" for d in result["deductions"])
    assert all(f["layer"] == "Base" for f in result["findings"])
    invalid_email = next(f for f in result["findings"] if f["code"] == "INVALID_EMAIL")
    assert (invalid_email["rule_name"], invalid_email["severity"]) == ("Valid email format", "Critical")


def test_score_has_a_floor_of_zero():
    assert final_score([{"points": 30}, {"points": 30}, {"points": 30}, {"points": 15}, {"points": 15}]) == 0
    assert final_score([{"points": 12.6}, {"points": 5.9}]) == 81.5


def test_critical_rule_rows_are_left_out_of_the_cleaned_file():
    result = run(rule({"type": "not_empty", "column": "supplier_id"}, severity="Critical"))
    assert result["cleaned"]["rows_kept"] == 4


# Validation of rule definitions (what an import or the builder may contain) ------------

@pytest.mark.parametrize("bad", [
    rule({"type": "pattern", "column": "iban", "pattern": "([A-Z"}),                    # does not compile
    rule({"type": "pattern", "column": "iban", "pattern": "a" * 201}),                  # too long
    rule({"type": "number_range", "column": "amount"}),                                 # no bounds
    rule({"type": "number_range", "column": "amount", "min": 5, "max": 1}),             # min > max
    rule({"type": "max_age_days", "column": "invoice_date", "days": 0}),                # not positive
    rule({"type": "allowed_values", "column": "currency", "values": []}),               # empty list
    rule({"type": "unknown", "column": "x"}),                                           # unknown type
    rule({"type": "not_empty", "column": "x"}, severity="Severe"),                      # unknown severity
    rule({"type": "not_empty", "column": "x", "extra": 1}),                             # unexpected field
    rule({"type": "conditional", "if_column": "a", "if_values": ["x"],                  # nested conditional
          "then": {"type": "conditional", "if_column": "b", "if_values": ["y"],
                   "then": {"type": "not_empty", "column": "c"}}}),
])
def test_invalid_rules_are_refused(bad):
    with pytest.raises(ValidationError):
        Rule.model_validate(bad)


def test_rule_ids_must_be_unique_in_a_set():
    check = {"type": "not_empty", "column": "x"}
    with pytest.raises(ValidationError):
        RuleSet.model_validate({"id": "s", "name": "S", "layer": "Domain", "rules": [rule(check), rule(check)]})


# Regex safety (patterns are user-supplied from Stage 4) ----------------------------------

@pytest.mark.parametrize("pattern", [
    "(a+)+$", "(\\w+\\s?)*", "(a|aa)*", "((ab){2,3})+", "(a)\\1", "(?=(x+)+)y", "(ab|a)+",
    "a*a*a*a*a*b", "\\d+\\d+\\d+\\d+x",  # no nesting, but n^k steps
])
def test_patterns_that_can_backtrack_for_minutes_are_refused(pattern):
    with pytest.raises(ValidationError, match="very slow"):
        Rule.model_validate(rule({"type": "pattern", "column": "iban", "pattern": pattern}))


@pytest.mark.parametrize("pattern", [
    "DE\\d{20}", "\\d{8}|\\d{12,14}", "[A-Z]\\d{2}(\\.\\d{1,2})?", "(\\d{2}){3}",
    "[^@\\s]+@[^@\\s]+\\.[A-Za-z]{2,}", "[A-Z0-9]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?",
    "([A-Z]|[0-9])+",  # single characters: Python merges them into one class, so nothing can backtrack
])
def test_ordinary_identifier_patterns_are_allowed(pattern):
    Rule.model_validate(rule({"type": "pattern", "column": "iban", "pattern": pattern}))


def test_a_pattern_rule_that_runs_too_long_stops_as_not_assessed(monkeypatch):
    from app import rules
    monkeypatch.setattr(rules, "PATTERN_TIME_LIMIT", -1)  # already past the deadline at the first row
    result = run(rule({"type": "pattern", "column": "iban", "pattern": "[A-Z]{2}\\d+"}, severity="Critical"))
    assert rule_result(result)["status"] == "not_assessed"
    assert "took longer" in rule_result(result)["not_assessed_reason"]
    assert failing_rows(result) == []


def test_refused_and_allowed_patterns_really_differ_in_speed():
    """The guard's limit is justified by timing: what it allows stays fast on a 1,000-character value."""
    import re, time
    start = time.perf_counter()
    re.fullmatch("a*a*a*b", "a" * 1000 + "c")  # three open repeats: the most the guard allows
    assert time.perf_counter() - start < 2


def test_rules_past_the_time_limit_are_skipped_and_say_so(monkeypatch):
    from app import quality
    checks = (rule({"type": "not_empty", "column": "iban"}, severity="Critical"),)
    normal = run(*checks)
    monkeypatch.setattr(quality, "CHECK_TIME_BUDGET", -1)
    late = run(*checks)
    assert rule_result(late)["status"] == "not_assessed"
    assert "time limit" in rule_result(late)["not_assessed_reason"]
    base = [d for d in normal["deductions"] if d["layer"] == "Base"]
    assert [d for d in late["deductions"] if d["layer"] == "Base"] == base
    assert [d["assessed"] for d in late["deductions"] if d["layer"] == "Organisation"] == [False]
