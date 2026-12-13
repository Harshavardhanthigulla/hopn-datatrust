"""Users and roles from the database: the environment Admin, invites, deactivation and new roles."""

import json
import logging
from datetime import timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import auth, db
from app.auth import admin_settings, ensure_admin
from app.main import app
from conftest import HASHES, PEOPLE, account, add_user

client = TestClient(app)
ENV = {"ADMIN_EMAIL": "Boss@Example.com", "ADMIN_PASSWORD": "a-long-admin-password"}
NEW = {"email": "new.person@example.com", "name": "New Person", "role": "Analyst", "department": "Finance"}
PASSWORD = "their-own-password"


def login(email: str, password: str):
    return client.post("/api/login", json={"email": email, "password": password})


def bearer(response) -> dict[str, str]:
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create(admin: dict, **changes):
    return client.post("/api/users", headers=admin, json={**NEW, **changes})


def accept(token: str, password: str = PASSWORD, name: str = "New Person"):
    return client.post("/api/invite/accept", json={"token": token, "name": name, "password": password})


def joined(admin: dict, **changes) -> tuple[int, dict]:
    """A user created and signed in through their link: (id, their headers)."""
    made = create(admin, **changes).json()
    return made["user"]["id"], bearer(accept(made["invite_token"]))


def column(user_id: int, name: str):
    with db.transaction() as conn:
        return conn.scalar(sa.select(db.users_table.c[name]).where(db.users_table.c.id == user_id))


def set_column(user_id: int, **values) -> None:
    with db.transaction() as conn:
        conn.execute(db.users_table.update().where(db.users_table.c.id == user_id).values(**values))


# The environment Admin ----------------------------------------------------------------------

def test_the_environment_admin_is_created_and_follows_the_settings():
    ensure_admin(ENV)
    first = login("boss@example.com", ENV["ADMIN_PASSWORD"])
    assert first.status_code == 200 and first.json()["user"]["role"] == "Admin"

    ensure_admin(ENV)  # a restart with the same settings keeps sessions
    assert client.get("/api/me", headers=bearer(first)).status_code == 200

    ensure_admin({**ENV, "ADMIN_PASSWORD": "a-different-password"})
    assert client.get("/api/me", headers=bearer(first)).status_code == 401, "a changed password ends sessions"
    assert login("boss@example.com", ENV["ADMIN_PASSWORD"]).status_code == 401
    assert login("boss@example.com", "a-different-password").status_code == 200

    ensure_admin({**ENV, "ADMIN_EMAIL": "other@example.com"})
    assert login("boss@example.com", "a-different-password").status_code == 401, "the old env Admin is retired"
    assert login("other@example.com", ENV["ADMIN_PASSWORD"]).status_code == 200


def test_a_restart_unlocks_and_restores_the_environment_admin():
    ensure_admin(ENV)
    with db.transaction() as conn:
        conn.execute(db.users_table.update().where(db.users_table.c.is_bootstrap).values(
            active=False, locked_until=db.utcnow() + timedelta(hours=1)))
    ensure_admin(ENV)
    assert login("boss@example.com", ENV["ADMIN_PASSWORD"]).status_code == 200


def test_render_refuses_to_start_without_admin_settings(caplog):
    for env in ({"RENDER": "true"}, {"RENDER": "true", "ADMIN_EMAIL": "a@example.com"}):
        with pytest.raises(RuntimeError, match="ADMIN_EMAIL"):
            admin_settings(env)
    with pytest.raises(RuntimeError, match="characters"):
        admin_settings({**ENV, "ADMIN_PASSWORD": "short"})
    with pytest.raises(RuntimeError, match="email"):
        admin_settings({**ENV, "ADMIN_EMAIL": "not-an-email"})
    with caplog.at_level(logging.WARNING, logger="hopn"):
        assert admin_settings({}) is None
    assert "ADMIN_EMAIL" in caplog.text


# Invites ------------------------------------------------------------------------------------

def test_an_invited_user_sets_their_own_password_and_gets_the_role(admin):
    made = create(admin, email="  New.Person@Example.com ")
    assert made.status_code == 201 and made.headers["cache-control"] == "no-store"
    user, token = made.json()["user"], made.json()["invite_token"]
    assert (user["email"], user["status"], user["created_by"]) == (NEW["email"], "invited", PEOPLE["admin"][0])
    assert column(user["id"], "invite_hash") != token and column(user["id"], "password_hash") is None
    assert login(NEW["email"], PASSWORD).status_code == 401

    seen = client.post("/api/invite/check", json={"token": token})
    assert seen.json() == {"email": NEW["email"], "name": "New Person", "role": "Analyst", "department": "Finance"}

    done = accept(token, name="  Chosen Name ")
    assert done.status_code == 200
    assert (done.json()["user"]["role"], done.json()["user"]["focus"], done.json()["user"]["name"]) == (
        "Analyst", "Finance", "Chosen Name")
    assert client.get("/api/me", headers=bearer(done)).status_code == 200
    assert login(NEW["email"], PASSWORD).status_code == 200
    assert accept(token).status_code == 400, "a link works once"
    assert client.post("/api/invite/check", json={"token": token}).status_code == 400


def test_bad_links_and_weak_passwords_are_refused(admin):
    made = create(admin).json()
    token, user_id = made["invite_token"], made["user"]["id"]
    assert accept("made-up-token").status_code == 400
    assert accept(token, password="short").status_code == 422
    assert accept(token, password=NEW["email"].upper()).status_code == 422
    assert accept(token, password="x" * 257).status_code == 422
    assert accept(token, name="   ").status_code == 422
    set_column(user_id, invite_expires=db.utcnow() - timedelta(seconds=1))
    assert accept(token).status_code == 400 and "expired" in accept(token).json()["detail"]


def test_a_new_link_replaces_the_old_one_and_resets_the_password(admin):
    user_id, headers = joined(admin)
    renewed = client.post(f"/api/users/{user_id}/invite", headers=admin)
    assert renewed.json()["user"]["status"] == "invited"
    assert client.get("/api/me", headers=headers).status_code == 401
    assert login(NEW["email"], PASSWORD).status_code == 401
    again = client.post(f"/api/users/{user_id}/invite", headers=admin).json()["invite_token"]
    assert accept(renewed.json()["invite_token"]).status_code == 400
    assert accept(again, password="a-second-password").status_code == 200


@pytest.mark.parametrize("changes, status", [
    ({"email": "not-an-email"}, 422), ({"name": " "}, 422), ({"role": "Owner"}, 400),
    ({"department": "Sales"}, 422), ({"password": "x" * 20}, 422), ({"email": "ANALYST@example.com"}, 409)])
def test_bad_new_users_are_refused(admin, changes, status):
    assert create(admin, **changes).status_code == status


# Changing users -----------------------------------------------------------------------------

def test_deactivating_and_changing_a_role_take_effect_at_once(admin):
    user_id, headers = joined(admin)
    changed = client.patch(f"/api/users/{user_id}", headers=admin, json={"role": "Viewer", "department": "Operations"})
    assert (changed.json()["role"], changed.json()["department"]) == ("Viewer", "Operations")
    assert client.get("/api/me", headers=headers).status_code == 401

    fresh = bearer(login(NEW["email"], PASSWORD))
    assert client.get("/api/me", headers=fresh).json()["permissions"] == ["view_results"]
    assert client.patch(f"/api/users/{user_id}", headers=admin, json={"active": False}).json()["status"] == "deactivated"
    assert client.get("/api/me", headers=fresh).status_code == 401
    assert login(NEW["email"], PASSWORD).status_code == 401
    assert client.post(f"/api/users/{user_id}/invite", headers=admin).status_code == 409

    client.patch(f"/api/users/{user_id}", headers=admin, json={"active": True})
    assert client.get("/api/me", headers=fresh).status_code == 401, "old tokens stay dead"
    assert login(NEW["email"], PASSWORD).status_code == 200


def test_deactivating_an_invited_user_kills_their_link(admin):
    made = create(admin).json()
    client.patch(f"/api/users/{made['user']['id']}", headers=admin, json={"active": False})
    assert accept(made["invite_token"]).status_code == 400


def test_nobody_changes_their_own_account_the_environment_admin_or_the_last_admin(admin):
    ensure_admin(ENV)
    with db.transaction() as conn:
        boss = conn.scalar(sa.select(db.users_table.c.id).where(db.users_table.c.is_bootstrap))
    for user_id in (account("admin").id, boss):
        for call in (client.patch(f"/api/users/{user_id}", headers=admin, json={"active": False}),
                     client.post(f"/api/users/{user_id}/invite", headers=admin)):
            assert call.status_code == 409, call.text
    assert client.patch("/api/users/999999", headers=admin, json={"active": False}).status_code == 404
    assert client.patch(f"/api/users/{boss}", headers=admin, json={}).status_code == 422


def test_the_last_active_admin_cannot_be_removed_by_another_role(admin):
    """A custom role with manage_users must still not be able to lock every Admin out."""
    with db.transaction() as conn:
        role_id = conn.execute(db.roles_table.insert().values(name="HR", description="")).inserted_primary_key[0]
        manage = conn.scalar(sa.select(db.permissions_table.c.id).where(db.permissions_table.c.code == "manage_users"))
        conn.execute(db.role_permissions_table.insert().values(role_id=role_id, permission_id=manage))
    add_user("hr@example.com", "HR", "All", HASHES["admin"])
    hr = bearer(login("hr@example.com", PEOPLE["admin"][1]))
    only_admin = account("admin").id
    for change in ({"active": False}, {"role": "Viewer"}):
        refused = client.patch(f"/api/users/{only_admin}", headers=hr, json=change)
        assert refused.status_code == 409 and "last active Admin" in refused.json()["detail"]


def test_a_new_role_is_only_data(admin):
    """An Auditor can see but not run or change anything, with no code change."""
    with db.transaction() as conn:
        role_id = conn.execute(db.roles_table.insert().values(
            name="Auditor", description="Reads only.")).inserted_primary_key[0]
        view = conn.scalar(sa.select(db.permissions_table.c.id).where(db.permissions_table.c.code == "view_results"))
        conn.execute(db.role_permissions_table.insert().values(role_id=role_id, permission_id=view))
    assert "Auditor" in [r["name"] for r in client.get("/api/roles", headers=admin).json()["roles"]]
    _, auditor = joined(admin, role="Auditor", department="All")
    assert client.get("/api/me", headers=auditor).json()["role"] == "Auditor"
    assert client.get("/api/rule-sets", headers=auditor).status_code == 200
    assert client.post("/api/check", headers=auditor, content=b"a\n1\n").status_code == 403


def test_seeding_again_keeps_changed_role_permissions():
    analyst = account("analyst")
    with db.transaction() as conn:
        role_id = conn.scalar(sa.select(db.roles_table.c.id).where(db.roles_table.c.name == "Analyst"))
        run = conn.scalar(sa.select(db.permissions_table.c.id).where(db.permissions_table.c.code == "run_checks"))
        conn.execute(db.role_permissions_table.delete().where(
            db.role_permissions_table.c.role_id == role_id, db.role_permissions_table.c.permission_id == run))
    db.seed()
    assert "run_checks" in analyst.permissions and "run_checks" not in account("analyst").permissions


# Who may call what --------------------------------------------------------------------------

@pytest.mark.parametrize("method, path", [
    ("get", "/api/users"), ("get", "/api/roles"), ("post", "/api/users"),
    ("patch", "/api/users/1"), ("post", "/api/users/1/invite")])
def test_only_user_managers_reach_user_management(analyst, viewer, method, path):
    body = {"post": NEW, "patch": {"role": "Admin"}}.get(method)
    for headers in (analyst, viewer):
        assert client.request(method, path, headers=headers, json=body).status_code == 403


def test_no_response_ever_contains_password_or_invite_data(admin):
    made = create(admin)
    user_id = made.json()["user"]["id"]
    for response in (made, client.get("/api/users", headers=admin), client.get("/api/roles", headers=admin),
                     client.patch(f"/api/users/{user_id}", headers=admin, json={"department": "All"})):
        text = json.dumps(response.json())
        for secret_name in ("password_hash", "salt", "invite_hash", "token_version"):
            assert secret_name not in text


# Signing in and out -------------------------------------------------------------------------

def test_five_wrong_passwords_lock_the_account_for_a_while():
    email, password, _ = PEOPLE["analyst"]
    user_id = account("analyst").id
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert login(email, "wrong-password").status_code == 401
    locked = login(email, password)
    assert locked.status_code == 429 and locked.headers["retry-after"] == "900"
    assert login(PEOPLE["admin"][0], PEOPLE["admin"][1]).status_code == 200, "other accounts are unaffected"
    set_column(user_id, locked_until=db.utcnow() - timedelta(seconds=1))
    assert login(email, password).status_code == 200


def test_a_successful_sign_in_resets_the_count():
    email, password, _ = PEOPLE["viewer"]
    for _ in range(auth.MAX_FAILED_LOGINS - 1):
        login(email, "wrong-password")
    assert login(email, password).status_code == 200
    assert column(account("viewer").id, "failed_logins") == 0


def test_sign_out_ends_the_token_and_a_new_sign_in_works_immediately():
    email, password, _ = PEOPLE["admin"]
    first = bearer(login(email, password))
    assert client.post("/api/logout", headers=first).status_code == 204
    assert client.get("/api/me", headers=first).status_code == 401
    assert client.get("/api/me", headers=bearer(login(email, password))).status_code == 200
