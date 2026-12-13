"""Stage 4: stored rule sets, Admin management, Analyst proposals and approval, JSON
export/import, and the 7-day run history, all through the API with real role tokens."""

import json
from datetime import timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import db, main
from app.main import app

client = TestClient(app)

CSV = b"id,cost_centre,amount\n1,CC-1,10\n2,,20\n3,CC-3,abc\n"
NOT_EMPTY = {"id": "cost-centre-required", "name": "Cost centre is required", "severity": "Warning",
             "focus": "Finance", "check": {"type": "not_empty", "column": "cost_centre"}}


def rule_codes(result: dict) -> set[str]:
    return {r["code"] for r in result["rule_results"]}


def find_rule(set_id: str, rule_id: str, headers: dict) -> dict:
    rule_set = client.get(f"/api/rule-sets/{set_id}", headers=headers).json()
    return next(r for r in rule_set["rules"] if r["id"] == rule_id)


def check(headers: dict, rule_sets: str, body: bytes = CSV):
    return client.post(f"/api/check?rule_sets={rule_sets}", headers=headers, content=body)


# ---------- seeded state and reading ----------

def test_packs_and_an_empty_organisation_set_are_seeded(viewer):
    response = client.get("/api/rule-sets", headers=viewer)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    sets = response.json()["rule_sets"]
    assert [s["id"] for s in sets] == ["supplier", "patient", "finance", "product", "organisation"]
    organisation = sets[-1]
    assert organisation["layer"] == "Organisation" and organisation["rules"] == [] and organisation["active"]
    assert all(len(s["rules"]) == 7 for s in sets[:4])


def test_seeding_again_keeps_an_admins_edits(admin):
    rule_id = client.get("/api/rule-sets/supplier", headers=admin).json()["rules"][0]["id"]
    client.patch(f"/api/rule-sets/supplier/rules/{rule_id}", headers=admin, json={"severity": "Info"})
    db.seed()
    assert find_rule("supplier", rule_id, admin)["severity"] == "Info"


def test_unknown_ids_get_404(viewer, admin):
    assert client.get("/api/rule-sets/nope", headers=viewer).status_code == 404
    assert client.post("/api/rule-sets/organisation/rules/nope/approve", headers=admin).status_code == 404
    assert client.get("/api/runs/99", headers=viewer).status_code == 404
    assert client.get("/api/rule-sets/Bad%20Id", headers=viewer).status_code == 422


# ---------- roles ----------

def test_viewer_can_read_but_never_write(viewer):
    assert client.get("/api/rule-sets", headers=viewer).status_code == 200
    assert client.get("/api/runs", headers=viewer).status_code == 200
    assert client.get("/api/rule-sets/finance/export", headers=viewer).status_code == 200
    writes = [
        ("post", "/api/rule-sets", {"id": "x", "name": "X", "layer": "Organisation"}),
        ("post", "/api/rule-sets/import", {"id": "x", "name": "X", "layer": "Organisation"}),
        ("put", "/api/rule-sets/organisation", {"id": "organisation", "name": "X", "layer": "Organisation"}),
        ("post", "/api/rule-sets/finance/deactivate", None),
        ("patch", "/api/rule-sets/finance/rules/x", {"severity": "Info"}),
        ("post", "/api/rule-sets/organisation/proposals", NOT_EMPTY),
        ("post", "/api/rule-sets/organisation/rules/x/approve", None),
        ("post", "/api/rule-sets/organisation/rules", NOT_EMPTY),
        ("put", "/api/rule-sets/organisation/rules/cost-centre-required", NOT_EMPTY),
        ("delete", "/api/rule-sets/finance/rules/x", None),
        ("post", "/api/rule-sets/reset", None),
    ]
    for method, url, body in writes:
        response = client.request(method, url, headers=viewer, json=body)
        assert response.status_code == 403, (method, url)
    assert check(viewer, "").status_code == 403


def test_a_refused_role_gets_403_even_with_an_invalid_body(viewer):
    assert client.post("/api/rule-sets", headers=viewer, json={"nonsense": True}).status_code == 403


def test_analyst_cannot_activate_a_rule(analyst):
    """The professor's required test: an Analyst can propose, but every way to activate is refused."""
    proposed = client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    assert proposed.status_code == 201 and proposed.json()["status"] == "proposed"

    attempts = [
        client.post("/api/rule-sets/organisation/rules/cost-centre-required/approve", headers=analyst),
        client.patch("/api/rule-sets/organisation/rules/cost-centre-required", headers=analyst,
                     json={"status": "active"}),
        client.put("/api/rule-sets/organisation", headers=analyst, json={
            "id": "organisation", "name": "Organisation rules", "layer": "Organisation",
            "rules": [{**NOT_EMPTY, "status": "active"}]}),
        client.post("/api/rule-sets/import?replace=true", headers=analyst, json={
            "id": "organisation", "name": "Organisation rules", "layer": "Organisation",
            "rules": [{**NOT_EMPTY, "status": "active"}]}),
        client.post("/api/rule-sets/finance/activate", headers=analyst),
        client.post("/api/rule-sets/organisation/rules", headers=analyst, json={**NOT_EMPTY, "id": "direct"}),
        client.put("/api/rule-sets/organisation/rules/cost-centre-required", headers=analyst,
                   json={**NOT_EMPTY, "status": "active"}),
    ]
    assert [a.status_code for a in attempts] == [403] * 7
    assert all("Analyst" in a.json()["detail"] for a in attempts)
    assert find_rule("organisation", "cost-centre-required", analyst)["status"] == "proposed"


# ---------- proposals and approval ----------

def test_a_proposal_does_nothing_until_an_admin_approves_it(analyst, admin):
    client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    before = check(analyst, "organisation").json()
    assert "organisation:cost-centre-required" not in rule_codes(before)

    approved = client.post("/api/rule-sets/organisation/rules/cost-centre-required/approve", headers=admin)
    assert approved.status_code == 200
    rule = approved.json()
    assert (rule["status"], rule["proposed_by"], rule["approved_by"]) == ("active", "analyst@example.com", "admin@example.com")

    after = check(analyst, "organisation").json()
    result = next(r for r in after["rule_results"] if r["code"] == "organisation:cost-centre-required")
    assert result["status"] == "failed" and result["rows_affected"] == 1 and result["layer"] == "Organisation"
    assert any(d["layer"] == "Organisation" and d["points"] > 0 for d in after["deductions"])


def test_a_proposal_cannot_choose_its_own_status_or_approver(analyst):
    sneaky = {**NOT_EMPTY, "status": "active", "approved_by": "admin@example.com", "proposed_by": "someone-else"}
    rule = client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=sneaky).json()
    assert (rule["status"], rule["proposed_by"], rule["approved_by"]) == ("proposed", "analyst@example.com", None)


def test_reject_and_the_rules_for_deciding(analyst, admin):
    client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    url = "/api/rule-sets/organisation/rules/cost-centre-required"
    assert client.patch(url, headers=admin, json={"status": "active"}).status_code == 409  # use approve
    assert client.post(f"{url}/reject", headers=admin).json()["status"] == "rejected"
    assert client.post(f"{url}/approve", headers=admin).status_code == 409  # only proposals are decided
    assert "organisation:cost-centre-required" not in rule_codes(check(analyst, "organisation").json())
    duplicate = client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    assert duplicate.status_code == 409


def test_an_admin_sets_severity_and_switches_rules_off(analyst, admin):
    client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    url = "/api/rule-sets/organisation/rules/cost-centre-required"
    client.post(f"{url}/approve", headers=admin)

    assert check(analyst, "organisation").json()["routing"]["summary"]["Reject"] == 0
    critical = client.patch(url, headers=admin, json={"severity": "Critical", "on_critical": "Reject"})
    assert critical.json()["severity"] == "Critical"
    assert check(analyst, "organisation").json()["routing"]["summary"]["Reject"] == 1

    assert client.patch(url, headers=admin, json={"status": "inactive"}).json()["status"] == "inactive"
    assert "organisation:cost-centre-required" not in rule_codes(check(analyst, "organisation").json())
    assert client.patch(url, headers=admin, json={}).status_code == 422
    assert client.patch(url, headers=admin, json={"severity": None}).status_code == 422
    assert client.patch(url, headers=admin, json={"severity": "Fatal"}).status_code == 422


def test_an_inactive_rule_set_cannot_be_chosen(analyst, admin):
    assert client.post("/api/rule-sets/finance/deactivate", headers=admin).json()["active"] is False
    refused = check(analyst, "finance")
    assert refused.status_code == 400 and "Not active" in refused.json()["detail"]
    client.post("/api/rule-sets/finance/activate", headers=admin)
    assert check(analyst, "finance").status_code == 200


def test_a_full_rule_set_refuses_more_proposals(analyst, admin):
    rules = [{"id": f"r{i}", "name": f"R{i}", "check": {"type": "not_empty", "column": "a"}} for i in range(200)]
    client.post("/api/rule-sets", headers=admin, json={"id": "full", "name": "Full", "layer": "Organisation",
                                                       "rules": rules})
    response = client.post("/api/rule-sets/full/proposals", headers=analyst, json=NOT_EMPTY)
    assert response.status_code == 422 and "200" in response.json()["detail"]


# ---------- admin writes and who-fields ----------

def test_admin_writes_record_who_from_the_token(admin):
    body = {"id": "ops", "name": "Ops rules", "layer": "Organisation", "updated_by": "mallory",
            "rules": [{**NOT_EMPTY, "approved_by": "mallory", "proposed_by": "mallory"}]}
    created = client.post("/api/rule-sets", headers=admin, json=body)
    assert created.status_code == 201
    data = created.json()
    assert data["updated_by"] == "admin@example.com" and data["updated_at"].endswith("Z")
    assert (data["rules"][0]["approved_by"], data["rules"][0]["proposed_by"]) == ("admin@example.com", None)

    assert client.post("/api/rule-sets", headers=admin, json=body).status_code == 409
    assert client.put("/api/rule-sets/ops", headers=admin, json={**body, "id": "other"}).status_code == 400
    renamed = client.put("/api/rule-sets/ops", headers=admin, json={**body, "name": "Operations rules"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Operations rules"


def test_admin_adds_edits_and_deletes_single_rules(admin, analyst):
    url = "/api/rule-sets/organisation/rules"
    added = client.post(url, headers=admin, json={**NOT_EMPTY, "approved_by": "mallory"})
    assert added.status_code == 201
    assert (added.json()["status"], added.json()["approved_by"]) == ("active", "admin@example.com")
    assert client.post(url, headers=admin, json=NOT_EMPTY).status_code == 409

    # Editing a proposal keeps it a proposal, whatever status the body carries.
    client.post("/api/rule-sets/organisation/proposals", headers=analyst, json={**NOT_EMPTY, "id": "idea"})
    edited = client.put(f"{url}/idea", headers=admin, json={**NOT_EMPTY, "id": "idea", "name": "Better", "status": "active"})
    assert (edited.json()["name"], edited.json()["status"], edited.json()["proposed_by"], edited.json()["approved_by"]) \
        == ("Better", "proposed", "analyst@example.com", None)
    assert client.put(f"{url}/idea", headers=admin, json=NOT_EMPTY).status_code == 400  # id mismatch
    assert client.put(f"{url}/nope", headers=admin, json={**NOT_EMPTY, "id": "nope"}).status_code == 404

    assert [r["id"] for r in client.delete(f"{url}/idea", headers=admin).json()["rules"]] == ["cost-centre-required"]
    assert client.delete(f"{url}/idea", headers=admin).status_code == 404


def test_reset_restores_the_demo_but_keeps_runs(admin, analyst):
    original = client.get("/api/rule-sets/supplier", headers=admin).json()["rules"]
    run_id = check(analyst, "").json()["run"]["id"]
    client.post("/api/rule-sets/supplier/deactivate", headers=admin)
    client.delete(f"/api/rule-sets/supplier/rules/{original[0]['id']}", headers=admin)
    client.post("/api/rule-sets/organisation/proposals", headers=analyst, json=NOT_EMPTY)
    client.post("/api/rule-sets", headers=admin, json={"id": "junk", "name": "Junk", "layer": "Organisation"})

    sets = client.post("/api/rule-sets/reset", headers=admin).json()["rule_sets"]
    assert [s["id"] for s in sets] == ["supplier", "patient", "finance", "product", "organisation"]
    assert sets[0]["active"] and sets[0]["rules"] == original and sets[-1]["rules"] == []
    assert client.get(f"/api/runs/{run_id}", headers=analyst).status_code == 200


# ---------- export and import ----------

def test_export_import_round_trip(viewer, admin):
    exported = client.get("/api/rule-sets/supplier/export", headers=viewer)
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="hopn-rules-supplier.json"'
    data = exported.json()

    copy = {**data, "id": "supplier-copy", "name": "Supplier (copy)"}
    imported = client.post("/api/rule-sets/import", headers=admin, json=copy)
    assert imported.status_code == 201
    stored = client.get("/api/rule-sets/supplier-copy", headers=viewer).json()
    assert [r["check"] for r in stored["rules"]] == [r["check"] for r in data["rules"]]
    assert stored["updated_by"] == "admin@example.com"

    again = client.post("/api/rule-sets/import", headers=admin, json=copy)
    assert again.status_code == 409 and "replace=true" in again.json()["detail"]
    replaced = client.post("/api/rule-sets/import?replace=true", headers=admin, json={**copy, "active": False})
    assert replaced.status_code == 200 and replaced.json()["active"] is False


@pytest.mark.parametrize("bad, reason", [
    ({"id": "x", "name": "X", "layer": "Organisation",
      "rules": [{"id": "r", "name": "R", "check": {"type": "magic", "column": "a"}}]}, "magic"),
    ({"id": "x", "name": "X", "layer": "Organisation",
      "rules": [{"id": "r", "name": "R", "check": {"type": "pattern", "column": "a", "pattern": "(a+)+$"}}]}, "slow"),
    ({"id": "x", "name": "X", "layer": "Base"}, "layer"),
    ({"id": "x", "name": "X", "layer": "Organisation", "owner": "me"}, "owner"),
    ({"id": "../etc", "name": "X", "layer": "Organisation"}, "id"),
])
def test_an_invalid_import_is_refused_with_the_reason(admin, bad, reason):
    response = client.post("/api/rule-sets/import", headers=admin, json=bad)
    assert response.status_code == 422
    assert reason in json.dumps(response.json())


def test_rule_set_bodies_have_their_own_bounded_limit(admin):
    def big_set(rule_count: int) -> dict:
        values = [f"value-{i:04d}-" + "x" * 180 for i in range(500)]  # ~100 KB per rule
        return {"id": "big", "name": "Big", "layer": "Organisation", "rules": [
            {"id": f"r{i}", "name": "R", "check": {"type": "allowed_values", "column": "a", "values": values}}
            for i in range(rule_count)]}

    assert client.post("/api/rule-sets/import", headers=admin, json=big_set(1)).status_code == 201  # > 64 KB
    too_big_to_store = client.post("/api/rule-sets/import?replace=true", headers=admin, json=big_set(6))
    assert too_big_to_store.status_code == 413 and "512 KB" in too_big_to_store.json()["detail"]
    too_big_to_send = client.post("/api/rule-sets/import", headers=admin, json=big_set(11))
    assert too_big_to_send.status_code == 413 and too_big_to_send.json()["detail"] == "The request is too large."
    assert client.post("/api/login", json={"email": "a", "password": "x" * 70_000}).status_code == 413


# ---------- run history ----------

def test_runs_are_saved_and_each_role_sees_its_own_view(analyst, viewer, admin):
    sample = client.get("/api/samples/supplier.csv", headers=analyst).content
    live = check(analyst, "supplier", sample).json()
    assert live["run"]["saved"] is True and live["run"]["kept_until"].endswith("Z")
    run_id = live["run"]["id"]

    runs = client.get("/api/runs", headers=viewer).json()
    assert runs["kept_days"] == 7
    assert runs["runs"][0] == {**runs["runs"][0], "id": run_id, "run_by": "analyst@example.com",
                               "rule_set_ids": ["supplier"], "score": live["score"], "rows": 60}

    as_viewer = client.get(f"/api/runs/{run_id}", headers=viewer).json()
    as_admin = client.get(f"/api/runs/{run_id}", headers=admin).json()
    assert as_viewer["score"] == as_admin["score"] == live["score"]
    assert as_viewer["deductions"] == as_admin["deductions"]
    assert as_viewer["view"]["focus"] == "Operations" and as_viewer["view"]["hidden_findings"] > 0
    assert as_admin["view"]["hidden_findings"] == 0
    assert all(f["focus"] in ("General", "Operations") for f in as_viewer["findings"])
    assert "csv" not in as_admin["cleaned"] and as_admin["cleaned"]["rows_kept"] == live["cleaned"]["rows_kept"]
    assert as_admin["run"]["id"] == run_id


def test_stored_runs_keep_only_the_first_100_routed_rows(analyst, admin):
    body = b"id,email\n" + b"".join(f"{i},not-an-email\n".encode() for i in range(250))
    run_id = check(analyst, "", body).json()["run"]["id"]
    routing = client.get(f"/api/runs/{run_id}", headers=admin).json()["routing"]
    assert len(routing["rows"]) == routing["rows_stored"] == 100 and routing["rows_with_issues"] == 250


def test_runs_older_than_7_days_disappear(analyst, viewer):
    old = check(analyst, "").json()["run"]["id"]
    new = check(analyst, "").json()["run"]["id"]
    with db.transaction() as conn:
        conn.execute(db.runs_table.update().where(db.runs_table.c.id == old)
                     .values(created_at=db.utcnow() - timedelta(days=7, minutes=1)))
    assert [r["id"] for r in client.get("/api/runs", headers=viewer).json()["runs"]] == [new]
    assert client.get(f"/api/runs/{old}", headers=viewer).status_code == 404
    assert db.purge_runs() == 1
    with db.transaction() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(db.runs_table)) == 1


def test_only_the_newest_runs_are_kept(analyst, monkeypatch):
    monkeypatch.setattr(db, "MAX_RUNS", 3)
    ids = [check(analyst, "").json()["run"]["id"] for _ in range(5)]
    assert [r["id"] for r in db.list_runs()] == ids[:1:-1]


# ---------- database problems and settings ----------

def test_database_errors_never_leak_details(viewer, analyst, monkeypatch):
    def down(*_args, **_kwargs):
        raise OperationalError("SELECT 1", {}, Exception("could not connect to secret-host.neon.tech"))

    monkeypatch.setattr(db, "list_rule_sets", down)
    response = client.get("/api/rule-sets", headers=viewer)
    assert response.status_code == 503 and response.headers["retry-after"] == "5"
    assert "secret-host" not in response.text and "database is not available" in response.json()["detail"]

    monkeypatch.setattr(db, "save_run", down)
    result = check(analyst, "")
    assert result.status_code == 200 and result.json()["run"]["saved"] is False
    assert main.analysis_lock.acquire(blocking=False)
    main.analysis_lock.release()


def test_database_url_settings():
    assert db.database_url({}) is None
    assert db.database_url({"DATABASE_URL": "postgresql://u:p@h/db?sslmode=require"}) == \
        "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert db.database_url({"DATABASE_URL": "postgres://u:p@h/db"}) == "postgresql+psycopg://u:p@h/db"
    with pytest.raises(RuntimeError, match="must be set on Render"):
        db.database_url({"RENDER": "true"})
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        db.database_url({"DATABASE_URL": "mysql://u:p@h/db"})
