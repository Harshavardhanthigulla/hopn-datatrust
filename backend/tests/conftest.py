"""Shared helpers: signed-in request headers for each demo role (no password hashing needed)."""

import pytest

from app.auth import ACCOUNTS, issue_token


def auth(username: str) -> dict[str, str]:
    token, _ = issue_token(ACCOUNTS[username])
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin() -> dict[str, str]:
    return auth("admin")


@pytest.fixture
def analyst() -> dict[str, str]:
    return auth("analyst")


@pytest.fixture
def viewer() -> dict[str, str]:
    return auth("viewer")
