from pathlib import Path

import pytest

from app.quality import QualityError, analyse, parse_date

SAMPLE = (Path(__file__).resolve().parent.parent / "app" / "sample.csv").read_bytes()

CLEAN = b"""customer_id,full_name,email,signup_date,country,amount
00101,Anna Schmidt,anna@example.com,2026-01-15,Germany,120.50
00102,Lukas Dubois,lukas@example.com,2026-02-20,France,99.00
00103,Sofia Visser,sofia@example.com,2026-03-25,Germany,15.75
00104,Jonas Gruber,jonas@example.com,2026-04-30,France,300
00105,Clara Rossi,clara@example.com,2026-05-14,Germany,42
"""


def route_of(result: dict, row: int) -> str:
    return next((r["route"] for r in result["routing"]["rows"] if r["row"] == row), result["routing"]["default_route"])


def test_clean_file_scores_100():
    result = analyse(CLEAN)
    assert result["score"] == 100
    assert result["routing"]["summary"]["Pass"] == 5


def test_deductions_reconcile_and_sample_lands_in_range():
    result = analyse(SAMPLE)
    total = sum(d["points"] for d in result["deductions"])
    assert result["score"] == pytest.approx(100 - total)
    assert 55 <= result["score"] <= 75
    for d in result["deductions"]:
        assert 0 <= d["points"] <= d["max_points"]


def test_exact_duplicates_keep_first_occurrence():
    data = CLEAN + b"00102,Lukas Dubois,lukas@example.com,2026-02-20,France,99.00\n"
    result = analyse(data)
    assert route_of(result, 2) == "Pass"
    assert route_of(result, 6) == "Reject"
    assert result["cleaned"]["rows_excluded"] == 1


def test_invalid_formats_and_ambiguous_dates():
    data = CLEAN + (
        b"00106,Mila Novak,mila@example,2026-02-30,Germany,abc\n"
        b"00107,Noah Larsen,noah@example.com,03/04/2026,France,10\n"
        b"00108,Lea Keller,lea@example.com,25/04/2026,Germany,11\n"
    )
    result = analyse(data)
    codes = {r["code"] for row in result["routing"]["rows"] if row["row"] == 6 for r in row["reasons"]}
    assert {"INVALID_EMAIL", "INVALID_DATE", "INVALID_NUMBER"} <= codes
    assert route_of(result, 6) == "Quarantine"
    assert route_of(result, 7) == "Pass with flag"  # ambiguous, left unconverted
    cleaned = result["cleaned"]["csv"]
    assert "03/04/2026" in cleaned and "2026-04-25" in cleaned


@pytest.mark.parametrize("raw, message", [
    (b"a,b\n1,2,3\n4,5\n", "Line 2 has 3 values but the header has 2"),  # no silent shifting
    (b"_row,x\n1,2\n", "reserved"),
    (b"a,a\n1,2\n", "unique"),
])
def test_malformed_files_are_rejected(raw, message):
    with pytest.raises(QualityError, match=message):
        analyse(raw)


def test_regressions_from_review():
    # A column named "email" is checked even when every value is broken.
    result = analyse(b"email,n\nfoo,1\nbar,2\nbaz,3\n")
    assert result["columns"][0]["type"] == "email"
    assert result["score"] < 100
    # Impossible slash dates are invalid, not ambiguous; equal parts convert safely.
    assert parse_date("00/04/2026") == ("invalid", None)
    assert parse_date("03/03/2026") == ("valid", "2026-03-03")
    assert parse_date("03/04/2026") == ("ambiguous", None)
    # Identifier columns are never re-cased, even if they look categorical.
    data = b"status_code,city\n" + b"ab,Berlin\nAB,Berlin\nab,Berlin\nab,Berlin\nab,berlin\n"
    cleaned = analyse(data)["cleaned"]["csv"]
    assert "AB,Berlin" in cleaned and "berlin" not in cleaned


def test_leading_zeros_are_preserved():
    result = analyse(CLEAN)
    assert "00101" in result["cleaned"]["csv"]
    assert route_of(result, 1) == "Pass"
