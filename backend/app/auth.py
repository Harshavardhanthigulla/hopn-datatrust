"""Demo login and server-side roles.

Three fixed demo accounts, one per role. Their passwords are published on the login page
because they are demo credentials, not secrets; they are still stored only as scrypt
hashes so the code follows the pattern a real account store would use.

A successful login returns a signed JWT. Every protected request is authorised from the
account the token names, looked up on the server: the role and focus are never taken
from the request, and a token cannot be edited without breaking its signature.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

log = logging.getLogger("hopn")

Role = Literal["Admin", "Analyst", "Viewer"]
Focus = Literal["All", "Finance", "Operations"]

ISSUER = "hopn-datatrust-api"
AUDIENCE = "hopn-datatrust"
ALGORITHM = "HS256"
TOKEN_LIFETIME = timedelta(hours=8)
LEEWAY_SECONDS = 30          # small clock differences between machines
MIN_SECRET_LENGTH = 32       # HS256 needs a long random key to resist guessing
MAX_TOKEN_LENGTH = 2048      # ours are ~350 characters; anything far longer is not ours
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}  # ~16 MB and ~80 ms per hash on a laptop
ORGANISATION = "demo"        # one demo organisation for now; several are listed as future work

# What each role may do. Endpoints check a permission, so this table is the single source of truth.
PERMISSIONS: dict[Role, frozenset[str]] = {
    "Admin": frozenset({"view_results", "run_checks", "propose_rules", "manage_rules"}),
    "Analyst": frozenset({"view_results", "run_checks", "propose_rules"}),
    "Viewer": frozenset({"view_results"}),
}


@dataclass(frozen=True)
class Account:
    username: str
    name: str
    role: Role
    focus: Focus
    salt: bytes
    password_hash: bytes

    @property
    def permissions(self) -> frozenset[str]:
        return PERMISSIONS[self.role]

    def public(self) -> dict:
        return {"username": self.username, "name": self.name, "role": self.role, "focus": self.focus,
                "organisation": ORGANISATION, "permissions": sorted(self.permissions)}


# Passwords: admin-demo, analyst-demo, viewer-demo (published on the login page).
ACCOUNTS = {a.username: a for a in (
    Account("admin", "Demo Admin", "Admin", "All",
            bytes.fromhex("e02bde2577540ee4a11a1bf6cbb1e995"),
            bytes.fromhex("b3765823be77501e9f85bce3ce4bb294d7b8f2e9f8cec5c6e37961b04ed24950")),
    Account("analyst", "Demo Analyst", "Analyst", "Finance",
            bytes.fromhex("0211d636edba156a9479cd6f2b1a07ca"),
            bytes.fromhex("3bb8521b2adb6a57b9c3ba614f008a460dfcba0c801ad4e767802356cec60ddd")),
    Account("viewer", "Demo Viewer", "Viewer", "Operations",
            bytes.fromhex("d6cbb2cac2c6ff322721d35e22b5d6d2"),
            bytes.fromhex("081c1167f05203fa8a6819a509eeda6f706682c432cd2a352af7e7c1149caa2c")),
)}
# Compared against when the username is unknown, so a wrong username takes as long as a wrong password.
_DUMMY = Account("", "", "Viewer", "All", b"\x00" * 16, b"\x00" * 32)

# Each hash costs ~16 MB, so at most two run at once: a burst of logins cannot exhaust the
# 512 MB instance or starve the checker. Others wait up to 5 s (a hash takes ~0.65 s at
# Render's 0.1 CPU), then are told to retry shortly.
_hash_slots = threading.BoundedSemaphore(2)


def load_secret(env: dict[str, str] | os._Environ = os.environ) -> str:
    """The signing key. Required on Render; a random one is used locally if it is not set.

    A random key means tokens stop working when the server restarts, which is fine on a
    laptop but would silently log everyone out in production, so there we refuse to start.
    """
    secret = env.get("AUTH_SECRET", "")
    if not secret:
        if env.get("RENDER"):
            raise RuntimeError("AUTH_SECRET is not set. Add it in the Render environment (use 'Generate').")
        log.warning("AUTH_SECRET is not set; using a random key, so logins reset when the server restarts.")
        return secrets.token_urlsafe(48)
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"AUTH_SECRET must be at least {MIN_SECRET_LENGTH} characters long.")
    return secret


SECRET = load_secret()


def _unauthorised(message: str) -> HTTPException:
    # RFC 6750: a 401 for a bearer token says which scheme the client should use.
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def authenticate(username: str, password: str) -> Account:
    """Check a username and password, or raise 401 (same message for either mistake)."""
    if not _hash_slots.acquire(timeout=5):
        raise HTTPException(429, "Too many sign-in attempts at once. Please try again in a moment.",
                            headers={"Retry-After": "2", "Cache-Control": "no-store"})
    try:
        account = ACCOUNTS.get(username.strip().lower(), _DUMMY)
        candidate = hashlib.scrypt(password.encode("utf-8"), salt=account.salt, **SCRYPT)
        valid = hmac.compare_digest(candidate, account.password_hash)
    finally:
        _hash_slots.release()
    if not valid or account is _DUMMY:
        raise _unauthorised("The username or password is incorrect.")
    return account


def issue_token(account: Account, now: datetime | None = None) -> tuple[str, int]:
    """A signed token naming the account. Role and focus are included for display only."""
    now = now or datetime.now(timezone.utc)
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": account.username, "org": ORGANISATION,
              "role": account.role, "focus": account.focus,
              "iat": now, "exp": now + TOKEN_LIFETIME}
    return jwt.encode(claims, SECRET, algorithm=ALGORITHM), int(TOKEN_LIFETIME.total_seconds())


def account_from_token(token: str) -> Account:
    """Verify signature, algorithm, issuer, audience and expiry, then look the account up."""
    if len(token) > MAX_TOKEN_LENGTH:
        raise _unauthorised("Your session is not valid. Please sign in again.")
    try:
        claims = jwt.decode(token, SECRET, algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER,
                            leeway=LEEWAY_SECONDS, options={"require": ["exp", "iat", "sub", "iss", "aud"]})
    except jwt.ExpiredSignatureError:
        raise _unauthorised("Your session has expired. Please sign in again.") from None
    except jwt.InvalidTokenError:
        raise _unauthorised("Your session is not valid. Please sign in again.") from None
    account = ACCOUNTS.get(claims["sub"]) if isinstance(claims["sub"], str) else None
    if account is None or claims.get("org") != ORGANISATION:
        raise _unauthorised("Your session is not valid. Please sign in again.")
    return account


bearer = HTTPBearer(auto_error=False, description="Sign in with POST /api/login and paste the access_token.")


def current_account(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    """Every protected endpoint depends on this: no valid token, no access."""
    if credentials is None:
        raise _unauthorised("Please sign in to use this feature.")
    return account_from_token(credentials.credentials)


def require(permission: str):
    """Dependency factory: the signed-in account must have `permission`, otherwise 403."""
    if permission not in PERMISSIONS["Admin"]:
        raise ValueError(f"unknown permission {permission!r}")  # catches typos at import time

    def dependency(account: Account = Depends(current_account)) -> Account:
        if permission not in account.permissions:
            raise HTTPException(403, f"Your role ({account.role}) cannot do this.",
                                headers={"Cache-Control": "no-store"})
        return account
    return dependency
