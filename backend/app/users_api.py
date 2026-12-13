"""User management (needs `manage_users`) and the two public calls behind an invite link.

A new user has no password. The Admin gets a one-time token to pass on as a link; only its
SHA-256 is stored, so the database never holds anything that could be used to sign in. The
user chooses their password themselves, so the Admin never knows it.

Users are deactivated, never deleted, so "run by" and "approved by" stay readable. Every
change to a user ends their sessions.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError

from . import db
from .auth import (MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, Account, hash_password, issue_token, load_account,
                   normalise_email, require)
from .rule_api import no_store

INVITE_LIFETIME = timedelta(hours=48)
BAD_INVITE = "This invite link is not valid or has expired. Ask your administrator for a new one."

Manager = Annotated[Account, Depends(require("manage_users"))]
UserId = Annotated[int, Path(ge=1, le=2**31 - 1)]
Department = Literal["All", "Finance", "Operations"]

router = APIRouter(prefix="/api", dependencies=[Depends(no_store)])


def _refuse(status: int, message: str) -> HTTPException:
    return HTTPException(status, message, headers={"Cache-Control": "no-store"})


def _digest(token: str) -> str:
    # The token is 256 random bits, so a fast hash is enough: there is nothing to guess.
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_invite() -> tuple[str, dict]:
    """A fresh token and the columns that record it."""
    token = secrets.token_urlsafe(32)
    return token, {"invite_hash": _digest(token), "invite_expires": db.utcnow() + INVITE_LIFETIME}


def _role_id(conn: sa.Connection, name: str) -> int:
    role_id = conn.scalar(sa.select(db.roles_table.c.id).where(db.roles_table.c.name == name))
    if role_id is None:
        raise _refuse(400, f"There is no role '{name}'.")
    return role_id


def _user_rows(conn: sa.Connection, *where) -> list[dict]:
    """Named columns only, so password hashes and invite data can never be returned by mistake."""
    users, roles = db.users_table, db.roles_table
    rows = conn.execute(
        sa.select(users.c.id, users.c.email, users.c.name, roles.c.name.label("role"), users.c.department,
                  users.c.active, users.c.is_bootstrap, users.c.password_hash.is_not(None).label("has_password"),
                  users.c.created_by, users.c.created_at)
        .join(roles, roles.c.id == users.c.role_id).where(*where).order_by(users.c.id)).all()
    return [{"id": r.id, "email": r.email, "name": r.name, "role": r.role, "department": r.department,
             "status": "deactivated" if not r.active else "active" if r.has_password else "invited",
             "is_bootstrap": r.is_bootstrap, "created_by": r.created_by, "created_at": db.iso(r.created_at)}
            for r in rows]


def _editable(conn: sa.Connection, user_id: int, manager: Account) -> dict:
    """The user to change, locked for this transaction. Refuses the accounts nobody may change here."""
    conn.execute(sa.select(db.users_table.c.id).where(db.users_table.c.id == user_id).with_for_update())
    found = _user_rows(conn, db.users_table.c.id == user_id)
    if not found:
        raise _refuse(404, "There is no such user.")
    if user_id == manager.id:
        raise _refuse(409, "You cannot change your own account.")
    if found[0]["is_bootstrap"]:
        raise _refuse(409, "This account is set by the server's environment and cannot be changed here.")
    return found[0]


def _keep_an_admin(conn: sa.Connection, user: dict) -> None:
    """Refuse to take away the last Admin who can sign in."""
    if user["role"] != "Admin" or user["status"] != "active":
        return
    others = _user_rows(conn, db.users_table.c.id != user["id"], db.roles_table.c.name == "Admin")
    if not any(other["status"] == "active" for other in others):
        raise _refuse(409, "This is the last active Admin. Create another Admin first.")


# ---------- management ----------

@router.get("/roles")
def list_roles(_: Manager) -> dict:
    """Each role with what it may do, for the create-user form."""
    roles, links, permissions = db.roles_table, db.role_permissions_table, db.permissions_table
    with db.transaction() as conn:
        rows = conn.execute(
            sa.select(roles.c.name, roles.c.description, permissions.c.code)
            .select_from(roles.outerjoin(links, links.c.role_id == roles.c.id)
                         .outerjoin(permissions, permissions.c.id == links.c.permission_id))
            .order_by(roles.c.id, permissions.c.code)).all()
    found: dict[str, dict] = {}
    for row in rows:
        role = found.setdefault(row.name, {"name": row.name, "description": row.description, "permissions": []})
        if row.code:
            role["permissions"].append(row.code)
    return {"roles": list(found.values())}


@router.get("/users")
def list_users(_: Manager) -> dict:
    with db.transaction() as conn:
        return {"users": _user_rows(conn)}


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=db.EMAIL_LENGTH)
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=32)
    department: Department


@router.post("/users", status_code=201)
def create_user(new: NewUser, manager: Manager) -> dict:
    """Create an invited user. The token is returned this once; it cannot be read back later."""
    email = normalise_email(new.email)
    if email is None:
        raise _refuse(422, "Enter a valid email address.")
    token, invite = _new_invite()
    users = db.users_table
    taken = _refuse(409, "A user with this email already exists.")
    try:
        with db.transaction() as conn:
            if conn.scalar(sa.select(users.c.id).where(users.c.email == email)):
                raise taken
            user_id = conn.execute(users.insert().values(
                email=email, name=new.name, role_id=_role_id(conn, new.role), department=new.department,
                org_id=manager.org_id, created_by=manager.email, created_at=db.utcnow(), **invite,
            )).inserted_primary_key[0]
            user = _user_rows(conn, users.c.id == user_id)[0]
    except IntegrityError:  # two Admins created the same email at once
        raise taken from None
    return {"user": user, "invite_token": token, "expires_at": db.iso(invite["invite_expires"])}


class UserChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = Field(default=None, min_length=1, max_length=32)
    department: Department | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def something_to_change(self) -> "UserChange":
        if self.role is None and self.department is None and self.active is None:
            raise ValueError("Send a role, a department or active.")
        return self


@router.patch("/users/{user_id}")
def change_user(user_id: UserId, change: UserChange, manager: Manager) -> dict:
    """Change a role or department, or deactivate or reactivate. Takes effect on the user's next request."""
    users = db.users_table
    with db.transaction() as conn:
        user = _editable(conn, user_id, manager)
        if (change.role not in (None, "Admin")) or change.active is False:
            _keep_an_admin(conn, user)
        values: dict = {"token_version": users.c.token_version + 1}
        if change.role is not None:
            values["role_id"] = _role_id(conn, change.role)
        if change.department is not None:
            values["department"] = change.department
        if change.active is not None:
            values["active"] = change.active
            values.update({"failed_logins": 0, "locked_until": None} if change.active
                          else {"invite_hash": None, "invite_expires": None})
        conn.execute(users.update().where(users.c.id == user_id).values(**values))
        return _user_rows(conn, users.c.id == user_id)[0]


@router.post("/users/{user_id}/invite")
def reinvite_user(user_id: UserId, manager: Manager) -> dict:
    """A new link, replacing any earlier one. For a user with a password this is a reset."""
    users = db.users_table
    token, invite = _new_invite()
    with db.transaction() as conn:
        user = _editable(conn, user_id, manager)
        if user["status"] == "deactivated":
            raise _refuse(409, "Reactivate the user before sending a new link.")
        _keep_an_admin(conn, user)
        conn.execute(users.update().where(users.c.id == user_id).values(
            salt=None, password_hash=None, failed_logins=0, locked_until=None,
            token_version=users.c.token_version + 1, **invite))
        user = _user_rows(conn, users.c.id == user_id)[0]
    return {"user": user, "invite_token": token, "expires_at": db.iso(invite["invite_expires"])}


# ---------- the invited person: no sign-in yet, the token is the proof ----------

class Invite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=100)


class Acceptance(Invite):
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


def _open_invite(token: str) -> tuple:
    """The conditions under which a token still works: known, unexpired, and the user still active."""
    users = db.users_table
    return users.c.invite_hash == _digest(token), users.c.invite_expires > db.utcnow(), users.c.active


@router.post("/invite/check")
def check_invite(invite: Invite) -> dict:
    """Who the link is for, so the page can say what the person is joining as."""
    with db.transaction() as conn:
        found = _user_rows(conn, *_open_invite(invite.token))
    if not found:
        raise _refuse(400, BAD_INVITE)
    return {key: found[0][key] for key in ("email", "name", "role", "department")}


@router.post("/invite/accept")
def accept_invite(acceptance: Acceptance) -> dict:
    """Set the password, use up the link and sign the person in."""
    users = db.users_table
    name = acceptance.name.strip()
    with db.transaction() as conn:
        found = _user_rows(conn, *_open_invite(acceptance.token))
    if not found:  # checked before hashing, so a made-up token costs the server almost nothing
        raise _refuse(400, BAD_INVITE)
    if not name:
        raise _refuse(422, "Enter your name.")
    if len(acceptance.password) < MIN_PASSWORD_LENGTH:
        raise _refuse(422, f"The password needs at least {MIN_PASSWORD_LENGTH} characters.")
    if acceptance.password.strip().lower() == found[0]["email"]:
        raise _refuse(422, "The password must not be your email address.")
    salt, password_hash = hash_password(acceptance.password)
    with db.transaction() as conn:
        # The same conditions again in the UPDATE itself: of two requests with one link, only one wins.
        used = conn.execute(users.update().where(*_open_invite(acceptance.token)).values(
            name=name, salt=salt, password_hash=password_hash, invite_hash=None, invite_expires=None))
        if used.rowcount != 1:
            raise _refuse(400, BAD_INVITE)
    account = load_account(users.c.id == found[0]["id"])
    if account is None:
        raise _refuse(400, BAD_INVITE)
    token, expires_in = issue_token(account)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "user": account.public()}
