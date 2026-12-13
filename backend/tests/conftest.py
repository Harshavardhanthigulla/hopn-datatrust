"""Shared helpers: signed-in request headers for each role, and a fresh database per test.

Tests reset the database before every test, so they must never reach a real one: any
DATABASE_URL in the shell is replaced before the app is imported. Set TEST_DATABASE_URL
to run the same tests against a throwaway Postgres (e.g. a local container).
"""

import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")  # empty = in-memory SQLite
for name in ("RENDER", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
    os.environ.pop(name, None)

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402

from app import db  # noqa: E402
from app.auth import Account, hash_password, issue_token, load_account  # noqa: E402

# Test-only accounts. Hashed once here, not before every test, to keep the suite quick.
PEOPLE = {role: (f"{role}@example.com", f"{role}-password-1", department) for role, department in
          (("admin", "All"), ("analyst", "Finance"), ("viewer", "Operations"))}
HASHES = {role: hash_password(password) for role, (_, password, _) in PEOPLE.items()}


def add_user(email: str, role: str, department: str, salted: tuple[bytes, bytes] | None, **extra) -> None:
    """Insert a user straight into the database."""
    with db.transaction() as conn:
        role_id = conn.scalar(sa.select(db.roles_table.c.id).where(db.roles_table.c.name == role))
        org_id = conn.scalar(sa.select(db.organisations_table.c.id))
        salt, password_hash = salted or (None, None)
        conn.execute(db.users_table.insert().values(
            email=email, name=f"Test {role}", role_id=role_id, org_id=org_id, department=department,
            salt=salt, password_hash=password_hash, created_by="tests", created_at=db.utcnow(), **extra))


def account(role: str) -> Account:
    return load_account(db.users_table.c.email == PEOPLE[role][0])


def auth(role: str) -> dict[str, str]:
    token, _ = issue_token(account(role))
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def fresh_store():
    """Every test starts from seeded rules, three users and no runs, so edits never leak between tests."""
    db.reset()
    for role, (email, _, department) in PEOPLE.items():
        add_user(email, role.title(), department, HASHES[role])


@pytest.fixture
def admin() -> dict[str, str]:
    return auth("admin")


@pytest.fixture
def analyst() -> dict[str, str]:
    return auth("analyst")


@pytest.fixture
def viewer() -> dict[str, str]:
    return auth("viewer")
