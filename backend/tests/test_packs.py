"""Layer 2: the four domain packs, their synthetic samples, and the compare rule type."""

import importlib.util
from pathlib import Path

import pytest

from app.domain_packs import PACK_IDS, load_packs, sample_path
from app.quality import analyse, find_fuzzy_column
from app.rules import Rule

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_pack_samples", ROOT / "scripts" / "make_pack_samples.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def run_pack(pack_id: str) -> dict:
    return analyse(sample_path(pack_id).read_bytes(), [load_packs()[pack_id]], today=generator.TODAY)


# The packs themselves --------------------------------------------------------------------

@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_pack_is_a_valid_explained_domain_rule_set(pack_id):
    pack = load_packs()[pack_id]
    assert pack.id == pack_id and pack.layer == "Domain" and pack.active
    assert 5 <= len(pack.rules) <= 8
    assert all(rule.description for rule in pack.rules), "every rule explains its source or reason"
    assert {rule.severity for rule in pack.rules} == {"Critical", "Warning", "Info"}
    kinds = {rule.check.type for rule in pack.rules}
    assert kinds & {"conditional", "compare"}, "each pack has at least one cross-field rule"
    assert len(kinds) >= 3


def test_packs_cover_both_role_views():
    foci = {rule.focus for pack in load_packs().values() for rule in pack.rules}
    assert foci == {"General", "Finance", "Operations"}


# Their samples ---------------------------------------------------------------------------

@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_sample_finds_exactly_the_planted_problems(pack_id):
    result = run_pack(pack_id)
    found = {r["code"].split(":", 1)[1]: r["rows_affected"] for r in result["rule_results"]}
    expected = {rule.id: generator.PLANTED[pack_id].get(rule.id, 0) for rule in load_packs()[pack_id].rules}
    assert found == expected
    assert all(r["status"] != "not_assessed" for r in result["rule_results"]), "sample has every column the pack needs"


@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_sample_shows_every_severity_and_a_domain_score_line(pack_id):
    result = run_pack(pack_id)
    domain = [f for f in result["findings"] if f["layer"] == "Domain"]
    assert {f["severity"] for f in domain} == {"Critical", "Warning", "Info"}
    assert all(f["rule_set"] == load_packs()[pack_id].name for f in domain)
    line = next(d for d in result["deductions"] if d["code"] == "DOMAIN_RULES")
    assert line["assessed"] and 0 < line["points"] <= 15
    assert set(result["routing"]["summary"]) == {"Pass", "Pass with flag", "Quarantine", "Reject"}
    assert result["routing"]["summary"]["Quarantine"] > 0 and result["routing"]["summary"]["Reject"] > 0


@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_committed_samples_match_the_generator(pack_id):
    on_disk = sample_path(pack_id).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == generator.BUILDERS[pack_id]()


@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_samples_are_synthetic(pack_id):
    text = sample_path(pack_id).read_text(encoding="utf-8")
    emails = [token for token in text.replace(",", " ").split() if "@" in token]
    assert all(e.endswith("@example.com") for e in emails)
    if pack_id == "patient":
        assert "name" not in text.splitlines()[0], "the patient sample has no name columns at all"


def test_conditional_rules_skip_rows_outside_their_condition():
    # The sample has a PKV patient with a short insurance number: the GKV-only rule must not flag it.
    result = run_pack("patient")
    rows = result["routing"]["rows"]
    flagged = [r["row"] for r in rows if any(x["code"] == "patient:kvnr-format" for x in r["reasons"])]
    data = sample_path("patient").read_text(encoding="utf-8").splitlines()[1:]
    assert all(data[row - 1].split(",")[2] == "GKV" for row in flagged)
    assert any(line.split(",")[1] == "B1234" for line in data)


# The compare rule type -------------------------------------------------------------------

DATES = b"""case_id,admission_date,discharge_date,dose_mg,max_dose_mg
C1,2026-06-01,2026-06-05,50,100
C2,2026-06-12,2026-06-09,120,100
C3,2026-06-12,,80,100
C4,2026-06-12,not a date,abc,100
C5,05.06.2026,2026-06-05,100,100
"""


def compare(**check) -> dict:
    rule = {"id": "r1", "name": "Compare", "severity": "Critical", "check": {"type": "compare", **check}}
    return analyse(DATES, [{"id": "org", "name": "Org", "layer": "Organisation", "rules": [rule]}])


def failed(result) -> list[int]:
    return sorted(r["row"] for r in result["routing"]["rows"] if any(x["code"] == "org:r1" for x in r["reasons"]))


def test_compare_dates_skips_empty_and_unreadable_values():
    result = compare(column="discharge_date", operator=">=", other_column="admission_date")
    assert failed(result) == [2]  # rows 3 and 4 are skipped; row 5 compares two formats of the same day
    assert result["rule_results"][0]["values_checked"] == 3
    finding = next(f for f in result["findings"] if f["code"] == "org:r1")
    assert finding["examples"][0]["detail"] == "'2026-06-09' in discharge_date is not on or after '2026-06-12' in admission_date"


def test_compare_numbers():
    result = compare(column="dose_mg", operator="<=", other_column="max_dose_mg", value_type="number")
    assert failed(result) == [2]  # 'abc' is skipped
    assert result["rule_results"][0]["values_checked"] == 4


def test_compare_with_a_missing_column_is_not_assessed():
    result = compare(column="discharge_date", operator=">=", other_column="arrival_date")
    assert result["rule_results"][0]["status"] == "not_assessed"


def test_compare_rejects_an_unknown_operator():
    with pytest.raises(Exception):
        Rule.model_validate({"id": "r", "name": "R", "check": {"type": "compare", "column": "a",
                                                               "operator": "!=", "other_column": "b"}})


# Fuzzy matching column choice (fixed while building the packs) ------------------------

def test_fuzzy_matching_never_uses_identifier_columns():
    columns = ["supplier_id", "kvnr"]
    types = {c: "text" for c in columns}
    data = {"supplier_id": [f"SUP-{i:04d}" for i in range(20)], "kvnr": [f"A{i:09d}" for i in range(20)]}
    assert find_fuzzy_column(columns, types, data)[0] is None


def test_fuzzy_matching_skips_columns_that_refer_to_another_party():
    columns = ["counterparty_name", "customer_name"]
    types = {c: "text" for c in columns}
    data = {"counterparty_name": ["Nordwind GmbH", "Alpenblick AG"] * 10,
            "customer_name": [f"Customer {chr(65 + i)}{chr(70 + i)}" for i in range(20)]}
    assert find_fuzzy_column(columns, types, data) == ("customer_name", "column name suggests a name or company")
    assert find_fuzzy_column(columns[:1], types, data)[0] is None
