"""Sign-in and server-side roles. Users, roles and permissions live in the database.

The first Admin comes from ADMIN_EMAIL and ADMIN_PASSWORD; every other user is created by an
Admin and sets their own password through a one-time link (see users_api.py). Passwords are
stored only as scrypt hashes.

A successful login returns a signed JWT that names the user. Every protected request looks
that user up again, so the role, focus and permissions are never taken from the request, and
deactivating a user or changing their role takes effect on their next request.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator

import jwt
import sqlalchemy as sa
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db

log = logging.getLogger("hopn")

ISSUER = "hopn-datatrust-api"
AUDIENCE = "hopn-datatrust"
ALGORITHM = "HS256"
TOKEN_LIFETIME = timedelta(hours=8)
LEEWAY_SECONDS = 30          # small clock differences between machines
MIN_SECRET_LENGTH = 32       # HS256 needs a long random key to resist guessing
MAX_TOKEN_LENGTH = 2048      # ours are ~350 characters; anything far longer is not ours
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}  # ~16 MB and ~80 ms per hash on a laptop
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256    # bounded so a huge value cannot slow hashing
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class Account:
    """One signed-in user, as loaded from the database for this request."""

    id: int
    email: str
    name: str
    role: str
    focus: str
    permissions: frozenset[str]
    org_id: int
    organisation: str
    token_version: int

    def public(self) -> dict:
        return {"id": self.id, "email": self.email, "name": self.name, "role": self.role, "focus": self.focus,
                "organisation": self.organisation, "permissions": sorted(self.permissions)}


def normalise_email(value: str) -> str | None:
    """Lower-cased and trimmed, or None if it does not look like an email address."""
    email = value.strip().lower()
    return email if len(email) <= db.EMAIL_LENGTH and EMAIL_PATTERN.match(email) else None


# ---------- password hashing ----------

# Each hash costs ~16 MB, so at most two run at once: a burst of requests cannot exhaust the
# 512 MB instance or starve the checker. Others wait up to 5 s (a hash takes ~0.65 s at
# Render's 0.1 CPU), then are told to retry shortly.
_hash_slots = threading.BoundedSemaphore(2)


@contextmanager
def _hash_slot() -> Iterator[None]:
    if not _hash_slots.acquire(timeout=5):
        raise HTTPException(429, "Too many sign-in attempts at once. Please try again in a moment.",
                            headers={"Retry-After": "2", "Cache-Control": "no-store"})
    try:
        yield
    finally:
        _hash_slots.release()


def _scrypt(password: str, salt: bytes) -> bytes:
    with _hash_slot():
        return hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)


def hash_password(password: str) -> tuple[bytes, bytes]:
    """A new random salt and the hash of `password` with it."""
    salt = secrets.token_bytes(16)
    return salt, _scrypt(password, salt)


# ---------- settings from the environment ----------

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


def admin_settings(env: dict[str, str] | os._Environ = os.environ) -> tuple[str, str] | None:
    """(email, password) of the first Admin. Required on Render; optional locally."""
    email, password = env.get("ADMIN_EMAIL", "").strip(), env.get("ADMIN_PASSWORD", "")
    if not email or not password:
        if env.get("RENDER"):
            raise RuntimeError("ADMIN_EMAIL and ADMIN_PASSWORD must be set in the Render environment.")
        log.warning("ADMIN_EMAIL and ADMIN_PASSWORD are not set, so no Admin can sign in.")
        return None
    address = normalise_email(email)
    if address is None:
        raise RuntimeError("ADMIN_EMAIL is not an email address.")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise RuntimeError(f"ADMIN_PASSWORD must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters long.")
    return address, password


def ensure_admin(env: dict[str, str] | os._Environ = os.environ) -> None:
    """Make the ADMIN_EMAIL account an active Admin with the ADMIN_PASSWORD, at every start.

    The environment is the source of truth: a changed password ends that account's sessions,
    and after a changed email the previous environment Admin is deactivated.
    """
    settings = admin_settings(env)
    if settings is None:
        return
    email, password = settings
    users = db.users_table
    with db.transaction() as conn:
        role_id = conn.scalar(sa.select(db.roles_table.c.id).where(db.roles_table.c.name == "Admin"))
        org_id = conn.scalar(sa.select(db.organisations_table.c.id).limit(1))
        row = conn.execute(sa.select(users.c.id, users.c.salt, users.c.password_hash, users.c.token_version)
                           .where(users.c.email == email)).first()
    unchanged = (row is not None and row.password_hash is not None
                 and hmac.compare_digest(_scrypt(password, row.salt), row.password_hash))
    values = {"role_id": role_id, "department": "All", "active": True, "is_bootstrap": True,
              "invite_hash": None, "invite_expires": None, "failed_logins": 0, "locked_until": None}
    if not unchanged:
        values["salt"], values["password_hash"] = hash_password(password)
        if row is not None:
            values["token_version"] = row.token_version + 1
    with db.transaction() as conn:
        conn.execute(users.update().where(users.c.is_bootstrap, users.c.email != email).values(
            is_bootstrap=False, active=False, token_version=users.c.token_version + 1))
        if row is None:
            conn.execute(users.insert().values(email=email, name="Administrator", org_id=org_id,
                                               created_by="environment", created_at=db.utcnow(), **values))
        else:
            conn.execute(users.update().where(users.c.id == row.id).values(**values))


SECRET = load_secret()


# ---------- accounts ----------

def load_account(*where) -> Account | None:
    """The active user matching `where`, with their role's permissions; None if they cannot act."""
    users, roles, links = db.users_table, db.roles_table, db.role_permissions_table
    permissions, organisations = db.permissions_table, db.organisations_table
    query = (sa.select(users.c.id, users.c.email, users.c.name, users.c.department, users.c.org_id,
                       users.c.token_version, roles.c.name.label("role"),
                       organisations.c.name.label("organisation"), permissions.c.code)
             .select_from(users.join(roles, roles.c.id == users.c.role_id)
                          .join(organisations, organisations.c.id == users.c.org_id)
                          .join(links, links.c.role_id == roles.c.id)
                          .join(permissions, permissions.c.id == links.c.permission_id))
             .where(users.c.active, *where))
    with db.transaction() as conn:
        rows = conn.execute(query).all()
    if not rows:
        return None
    first = rows[0]
    return Account(first.id, first.email, first.name, first.role, first.department,
                   frozenset(r.code for r in rows), first.org_id, first.organisation, first.token_version)


def _unauthorised(message: str) -> HTTPException:
    # RFC 6750: a 401 for a bearer token says which scheme the client should use.
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def _record_failure(user_id: int) -> None:
    """Count in SQL, so parallel wrong guesses cannot overwrite each other's count."""
    users = db.users_table
    with db.transaction() as conn:
        conn.execute(users.update().where(users.c.id == user_id).values(failed_logins=users.c.failed_logins + 1))
        if conn.scalar(sa.select(users.c.failed_logins).where(users.c.id == user_id)) >= MAX_FAILED_LOGINS:
            conn.execute(users.update().where(users.c.id == user_id).values(
                failed_logins=0, locked_until=db.utcnow() + LOCKOUT))


def authenticate(email: str, password: str) -> Account:
    """Check an email and password, or raise 401 (same message for either mistake).

    After 5 wrong passwords the account is locked for 15 minutes, even for the right one.
    """
    users = db.users_table
    with db.transaction() as conn:
        row = conn.execute(sa.select(users.c.id, users.c.salt, users.c.password_hash, users.c.active,
                                     users.c.locked_until)
                           .where(users.c.email == email.strip().lower())).first()
    if row is not None and row.locked_until is not None and row.locked_until > db.utcnow():
        raise HTTPException(429, "Too many failed sign-ins. Please try again in 15 minutes.",
                            headers={"Retry-After": str(int(LOCKOUT.total_seconds())), "Cache-Control": "no-store"})
    usable = row is not None and row.active and row.password_hash is not None
    # An unknown or unusable account is still hashed, so it takes as long as a wrong password.
    candidate = _scrypt(password, row.salt if usable else b"\x00" * 16)
    valid = hmac.compare_digest(candidate, row.password_hash if usable else b"\x00" * 32)
    account = load_account(users.c.id == row.id) if valid and usable else None
    if account is None:
        if usable and not valid:
            _record_failure(row.id)
        raise _unauthorised("The email or password is incorrect.")
    with db.transaction() as conn:
        conn.execute(users.update().where(users.c.id == account.id).values(failed_logins=0, locked_until=None))
    return account


def end_sessions(user_id: int) -> None:
    """Every token issued to this user so far stops working."""
    users = db.users_table
    with db.transaction() as conn:
        conn.execute(users.update().where(users.c.id == user_id).values(token_version=users.c.token_version + 1))


# ---------- tokens ----------

def issue_token(account: Account, now: datetime | None = None) -> tuple[str, int]:
    """A signed token naming the user. Role and focus are included for display only."""
    now = now or datetime.now(timezone.utc)
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": str(account.id), "org": str(account.org_id),
              "ver": account.token_version, "role": account.role, "focus": account.focus,
              "iat": now, "exp": now + TOKEN_LIFETIME}
    return jwt.encode(claims, SECRET, algorithm=ALGORITHM), int(TOKEN_LIFETIME.total_seconds())


def account_from_token(token: str) -> Account:
    """Verify signature, algorithm, issuer, audience and expiry, then look the user up."""
    invalid = "Your session is not valid. Please sign in again."
    if len(token) > MAX_TOKEN_LENGTH:
        raise _unauthorised(invalid)
    try:
        claims = jwt.decode(token, SECRET, algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER,
                            leeway=LEEWAY_SECONDS, options={"require": ["exp", "iat", "sub", "iss", "aud"]})
    except jwt.ExpiredSignatureError:
        raise _unauthorised("Your session has expired. Please sign in again.") from None
    except jwt.InvalidTokenError:
        raise _unauthorised(invalid) from None
    subject = claims["sub"]
    if not (subject.isascii() and subject.isdigit() and len(subject) <= 9):
        raise _unauthorised(invalid)
    account = load_account(db.users_table.c.id == int(subject))
    if account is None or claims.get("org") != str(account.org_id) or claims.get("ver") != account.token_version:
        raise _unauthorised(invalid)
    return account


bearer = HTTPBearer(auto_error=False, description="Sign in with POST /api/login and paste the access_token.")


def current_account(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Account:
    """Every protected endpoint depends on this: no valid token, no access."""
    if credentials is None:
        raise _unauthorised("Please sign in to use this feature.")
    return account_from_token(credentials.credentials)


def require(permission: str):
    """Dependency factory: the signed-in user's role must have `permission`, otherwise 403."""
    if permission not in db.PERMISSIONS:
        raise ValueError(f"unknown permission {permission!r}")  # catches typos at import time

    def dependency(account: Account = Depends(current_account)) -> Account:
        if permission not in account.permissions:
            raise HTTPException(403, f"Your role ({account.role}) cannot do this.",
                                headers={"Cache-Control": "no-store"})
        return account
    return dependency
