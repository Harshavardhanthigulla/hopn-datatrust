import asyncio
import csv
import io
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app import main, quality
from app.auth import ACCOUNTS


def test_fuzzy_is_advisory_and_severity_wins():
    result = quality.analyse(b"name,email\nJohn Smith,john@example.com\nJohn Smith,other@example.com\nJohn Smith,broken\nJohn Smith,broken\n")
    rows = {r["row"]: r for r in result["routing"]["rows"]}
    assert rows[2]["route"] == "Pass with flag"
    assert rows[3]["route"] == "Quarantine"
    assert rows[4]["route"] == "Reject"
    assert any(r.get("matches_row") == 1 for r in rows[2]["reasons"])
    assert 1 not in rows and result["routing"]["default_route"] == "Pass"
    duplicate_deductions = [d for d in result["deductions"] if "DUPLICATES" in d["code"]]
    assert sum(d["max_points"] for d in duplicate_deductions) == 25
    assert result["score"] == round(100 - sum(d["points"] for d in result["deductions"]), 1)


def test_sorted_neighbourhood_detects_nearby_but_can_miss_distant_values():
    assert quality.fuzzy_pairs(["Acme Company", "Acme Compan"], set())[0]
    # These are similar enough, but six intervening values put them outside the window.
    values = ["Acme Company", "Kcme Company"] + [f"Bravo {i}" for i in range(6)]
    pairs, count = quality.fuzzy_pairs(values, set())
    assert count == 8
    assert not any({p["row"], p["matches_row"]} == {1, 2} for p in pairs)


@pytest.mark.parametrize("limit,value,raw,message", [
    ("MAX_ROWS", 2, b"a\n1\n2\n3\n", "row limit"),
    ("MAX_COLUMNS", 2, b"a,b,c\n1,2,3\n", "column limit"),
    ("MAX_CELLS", 3, b"a,b\n1,2\n3,4\n", "cell limit"),
])
def test_dimension_limits_are_enforced_during_parsing(monkeypatch, limit, value, raw, message):
    monkeypatch.setattr(quality, limit, value)
    def forbidden(*args, **kwargs):
        raise AssertionError("DataFrame must not be built for an oversized shape")
    monkeypatch.setattr(quality.pd, "DataFrame", forbidden)
    with pytest.raises(quality.QualityError, match=message) as error:
        quality.read_csv(raw)
    assert error.value.status == 413


def test_dimension_boundary_is_accepted(monkeypatch):
    monkeypatch.setattr(quality, "MAX_ROWS", 2)
    monkeypatch.setattr(quality, "MAX_COLUMNS", 2)
    monkeypatch.setattr(quality, "MAX_CELLS", 4)
    assert quality.read_csv(b"a,b\n1,2\n3,4\n")[0].shape == (2, 2)


def test_compact_routing_and_consistency():
    result = quality.analyse(b"id,city\n1,Berlin\n2,Berlin\n3,Berlin\n4,berlin\n5,Berlin \n")
    assert result["routing"]["summary"]["Pass"] == 3
    assert [r["row"] for r in result["routing"]["rows"]] == [4, 5]
    assert all("detail" not in reason for row in result["routing"]["rows"] for reason in row["reasons"])
    assert result["reason_codes"]["INCONSISTENT_FORMAT"]
    assert "berlin" not in result["cleaned"]["csv"]


def test_safe_export_keeps_delimiter_unicode_and_negative_numbers():
    raw = "id;city;note;amount\n001;München;=2+2;-12.50\n002;Köln;@SUM(A1);+4\n003;Bonn;ordinary;2\n".encode()
    result = quality.analyse(raw)
    exported = result["cleaned"]["csv"]
    assert exported.startswith("\ufeff_row;_route;")
    rows = list(csv.DictReader(io.StringIO(exported.lstrip("\ufeff")), delimiter=";"))
    assert rows[0]["city"] == "München"
    assert rows[0]["id"] == "001"
    assert rows[0]["amount"] == "-12.50" and rows[1]["amount"] == "+4"
    assert rows[0]["note"] == "'=2+2" and rows[1]["note"] == "'@SUM(A1)"
    assert quality.spreadsheet_safe("\t=2+2").startswith("'")
    assert quality.spreadsheet_safe("-cmd").startswith("'")
    assert quality.spreadsheet_safe("-12.50") == "-12.50"


@pytest.mark.parametrize("delimiter", [",", ";"])
def test_cleaned_download_can_be_checked_again(delimiter):
    original = "id,city,joined\n001,Berlin,05.01.2026\n002,Berlin,03/04/2026\n003,Berlin,2026-01-07\n".replace(",", delimiter)
    first = quality.analyse(original.encode())
    again = quality.analyse(first["cleaned"]["csv"].encode())
    assert again["file"]["ignored_columns"] == ["_row", "_route"]
    assert [c["name"] for c in again["columns"]] == ["id", "city", "joined"]
    # The ambiguous date was never converted, so it is still flagged.
    assert again["routing"]["summary"]["Pass with flag"] == 1
    assert again["cleaned"]["csv"] == first["cleaned"]["csv"]


@pytest.mark.parametrize("raw", [
    b"_row,_route,a\n1,Berlin,x\n",       # not one of our routes
    b"_row,_route,a\nabc,Pass,x\n",       # not a row number
    b"_row,_route,a\n1,Quarantine,x\n",   # we never export this route
    b"a,_row,_route\nx,1,Pass\n",         # not where we put them
    b"_route,a\nPass,x\n",                # only one of the pair
    b"_row,_route\n1,Pass\n",             # no data columns left
])
def test_reserved_columns_are_still_protected(raw):
    with pytest.raises(quality.QualityError, match="reserved"):
        quality.analyse(raw)


def test_export_columns_do_not_count_towards_limits(monkeypatch):
    monkeypatch.setattr(quality, "MAX_COLUMNS", 2)
    monkeypatch.setattr(quality, "MAX_CELLS", 2)
    assert quality.read_csv(b"_row,_route,a,b\n1,Pass,x,y\n")[0].shape == (1, 2)


def test_busy_requests_and_cors(monkeypatch, analyst):
    entered, release = Event(), Event()
    original = main.analyse
    def slow(*args):
        entered.set()
        assert release.wait(10)
        return original(*args)
    monkeypatch.setattr(main, "analyse", slow)
    with TestClient(main.app) as client, ThreadPoolExecutor() as pool:
        first = pool.submit(client.post, "/api/check", content=b"a\n1\n", headers=analyst)
        try:
            assert entered.wait(5)
            busy = client.post("/api/check", content=b"a\n2\n", headers={**analyst, "Origin": "http://localhost:3000"})
            assert busy.status_code == 503
            assert busy.headers["retry-after"] == "3"
            assert busy.headers["access-control-allow-origin"] == "http://localhost:3000"
            assert client.get("/health").status_code == 200
        finally:
            release.set()
        assert first.result().status_code == 200
        assert client.post("/api/check", content=b"a\n2\n", headers=analyst).status_code == 200
        for origin, expected in [("http://localhost:3000", 200), ("https://unknown.example", 400)]:
            response = client.options("/api/check", headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type, authorization"})
            assert response.status_code == expected


def test_stalled_upload_times_out_and_frees_the_slot(monkeypatch):
    monkeypatch.setattr(main, "UPLOAD_TIMEOUT_SECONDS", 0.05)

    class Stalled:
        headers: dict = {}

        async def stream(self):
            yield b"a\n"
            await asyncio.sleep(5)

    with pytest.raises(quality.QualityError, match="took too long") as error:
        asyncio.run(main.check(Stalled(), account=ACCOUNTS["analyst"]))
    assert error.value.status == 408
    assert main.analysis_lock.acquire(blocking=False)
    main.analysis_lock.release()


def test_health_accepts_get_and_head():
    with TestClient(main.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.head("/health").status_code == 200


def test_parse_error_releases_analysis_slot(analyst):
    with TestClient(main.app) as client:
        assert client.post("/api/check", content=b"a,b\n1,2,3\n", headers=analyst).status_code == 400
        assert client.post("/api/check", content=b"a\n1\n", headers=analyst).status_code == 200
