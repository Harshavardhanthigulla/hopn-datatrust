"""Shared helpers: signed-in request headers for each demo role, and a fresh database per test.

Tests reset the database before every test, so they must never reach a real one: any
DATABASE_URL in the shell is replaced before the app is imported. Set TEST_DATABASE_URL
to run the same tests against a throwaway Postgres (e.g. a local container).
"""

import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")  # empty = in-memory SQLite
os.environ.pop("RENDER", None)

import pytest  # noqa: E402

from app import db  # noqa: E402
from app.auth import ACCOUNTS, issue_token  # noqa: E402


def auth(username: str) -> dict[str, str]:
    token, _ = issue_token(ACCOUNTS[username])
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def fresh_store():
    """Every test starts from the seeded rule sets and no runs, so edits never leak between tests."""
    db.reset()


@pytest.fixture
def admin() -> dict[str, str]:
    return auth("admin")


@pytest.fixture
def analyst() -> dict[str, str]:
    return auth("analyst")


@pytest.fixture
def viewer() -> dict[str, str]:
    return auth("viewer")
