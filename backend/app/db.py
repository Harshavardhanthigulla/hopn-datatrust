"""Storage for rule sets and check runs: Neon Postgres live, in-memory SQLite locally and in tests.

SQLAlchemy Core with plain synchronous calls: FastAPI runs `def` endpoints in worker threads,
and the demo's traffic is small, so async database access would add complexity for nothing.
Tables are created at startup (no migrations yet; listed as open).

Rule sets are stored as validated JSON, so what is saved, exported and imported is exactly
the `RuleSet` model. Every write is checked again with that model before it reaches the table.
Runs keep the result without the cleaned file and with the first 100 routed rows, for 7 days.

Access control is data: a user has one role, and `role_permissions` says what that role may do.
Adding a role means adding rows, not changing code (see auth.py and users_api.py).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator

import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.pool import StaticPool

from .domain_packs import PACK_IDS, load_packs
from .rules import RuleSet

log = logging.getLogger("hopn")

RUN_RETENTION = timedelta(days=7)
MAX_RUNS = 500                    # newest kept; a cap so repeated uploads cannot fill the free database
MAX_RULE_SET_BYTES = 512 * 1024   # stored JSON of one rule set, proposals included
STORED_ROWS = 100                 # routed rows kept per run (all rows are in the live result and downloads)
ORGANISATION_SET = {
    "id": "organisation", "name": "Organisation rules", "layer": "Organisation",
    "description": "Rules this organisation defines in the interface, without code.", "active": True, "rules": [],
}

EMAIL_LENGTH = 254                # longest address email allows; who-fields below hold an email
ORGANISATION_NAME = "HOPn Demo"   # one organisation for now; several are listed as future work
DEPARTMENTS = ("All", "Finance", "Operations")  # the focuses rules are tagged with (rules.Focus)
PERMISSIONS = {
    "view_results": "See check results and rules",
    "run_checks": "Upload data and run checks",
    "propose_rules": "Propose new rules for approval",
    "manage_rules": "Create, edit, approve and activate rules",
    "manage_users": "Create, change and deactivate users",
}
# The roles a new database starts with. "Admin" is always given every permission.
DEFAULT_ROLES = {
    "Admin": ("Manages rules and users.", tuple(PERMISSIONS)),
    "Analyst": ("Runs checks and proposes rules.", ("view_results", "run_checks", "propose_rules")),
    "Viewer": ("Sees results only.", ("view_results",)),
}

JSON = sa.JSON().with_variant(JSONB(), "postgresql")
metadata = sa.MetaData()

organisations_table = sa.Table(
    "organisations", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(120), nullable=False, unique=True),
)

roles_table = sa.Table(
    "roles", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(32), nullable=False, unique=True),
    sa.Column("description", sa.String(200), nullable=False, default=""),
)

permissions_table = sa.Table(
    "permissions", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("code", sa.String(32), nullable=False, unique=True),
    sa.Column("description", sa.String(200), nullable=False),
)

role_permissions_table = sa.Table(
    "role_permissions", metadata,
    sa.Column("role_id", sa.ForeignKey("roles.id"), primary_key=True),
    sa.Column("permission_id", sa.ForeignKey("permissions.id"), primary_key=True),
)

users_table = sa.Table(
    "users", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("org_id", sa.ForeignKey("organisations.id"), nullable=False),
    sa.Column("email", sa.String(EMAIL_LENGTH), nullable=False, unique=True),  # stored in lower case
    sa.Column("name", sa.String(80), nullable=False),
    sa.Column("role_id", sa.ForeignKey("roles.id"), nullable=False),
    sa.Column("department", sa.String(16), nullable=False),
    sa.Column("salt", sa.LargeBinary),
    sa.Column("password_hash", sa.LargeBinary),          # empty until the invite is accepted
    sa.Column("active", sa.Boolean, nullable=False, default=True),
    sa.Column("is_bootstrap", sa.Boolean, nullable=False, default=False),  # the ADMIN_EMAIL account
    sa.Column("invite_hash", sa.String(64), unique=True),  # SHA-256 of the one-time link token
    sa.Column("invite_expires", sa.DateTime),
    sa.Column("failed_logins", sa.Integer, nullable=False, default=0),
    sa.Column("locked_until", sa.DateTime),
    sa.Column("token_version", sa.Integer, nullable=False, default=0),  # raised to end every session
    sa.Column("created_by", sa.String(EMAIL_LENGTH), nullable=False),
    sa.Column("created_at", sa.DateTime, nullable=False),
)

rule_sets_table = sa.Table(
    "rule_sets", metadata,
    sa.Column("id", sa.String(50), primary_key=True),
    sa.Column("position", sa.Integer, nullable=False),    # display order: built-in packs first
    sa.Column("builtin", sa.Boolean, nullable=False, default=False),
    sa.Column("name", sa.String(120), nullable=False),
    sa.Column("layer", sa.String(20), nullable=False),
    sa.Column("active", sa.Boolean, nullable=False),
    sa.Column("data", JSON, nullable=False),               # the full RuleSet as JSON
    sa.Column("updated_by", sa.String(EMAIL_LENGTH)),
    sa.Column("updated_at", sa.DateTime, nullable=False),  # naive UTC on every database
)

runs_table = sa.Table(
    "check_runs", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("created_at", sa.DateTime, nullable=False, index=True),
    sa.Column("run_by", sa.String(EMAIL_LENGTH), nullable=False),
    sa.Column("rule_set_ids", JSON, nullable=False),
    sa.Column("score", sa.Float, nullable=False),
    sa.Column("rows", sa.Integer, nullable=False),
    sa.Column("result", JSON, nullable=False),
)


class StoreError(Exception):
    """A request the store cannot carry out (unknown id, conflict, too large), with an HTTP status."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.message, self.status = message, status


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat() + "Z"


def database_url(env: dict[str, str] | os._Environ = os.environ) -> str | None:
    """The SQLAlchemy URL from DATABASE_URL, or None for local in-memory storage.

    On Render the API refuses to start without it, so a missing setting cannot silently
    turn saved rules and results into data that vanishes on every restart. Neon gives
    `postgresql://…` (or `postgres://…`) URLs; those are pointed at the psycopg 3 driver.
    """
    url = env.get("DATABASE_URL", "").strip()
    if not url:
        if env.get("RENDER"):
            raise RuntimeError("DATABASE_URL must be set on Render (the Neon pooled connection string).")
        return None
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    if url.startswith(("postgresql+psycopg://", "sqlite")):
        return url
    raise RuntimeError("DATABASE_URL must be a PostgreSQL connection string.")


def make_engine(url: str | None) -> sa.Engine:
    """In-memory SQLite (one shared connection) locally; a small pool for Postgres.

    `pool_pre_ping` and `pool_recycle` replace connections Neon closed while it was idle.
    `prepare_threshold=None` turns off server-side prepared statements, which Neon's pooled
    (PgBouncer) endpoint may not keep between transactions.
    """
    if url is None:
        return sa.create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    if url.startswith("sqlite"):
        return sa.create_engine(url)
    return sa.create_engine(url, pool_size=5, max_overflow=2, pool_timeout=10, pool_pre_ping=True,
                            pool_recycle=300, connect_args={"connect_timeout": 10, "prepare_threshold": None})


engine = make_engine(database_url())
# One in-memory SQLite connection is shared by all threads, so transactions take turns.
_sqlite_turns = threading.Lock() if engine.dialect.name == "sqlite" else None


@contextmanager
def transaction() -> Iterator[sa.Connection]:
    if _sqlite_turns is None:
        with engine.begin() as conn:
            yield conn
        return
    with _sqlite_turns, engine.begin() as conn:
        yield conn


def init() -> None:
    """Create the tables, add missing roles and built-in rule sets, and drop expired runs."""
    metadata.create_all(engine)
    seed()
    purge_runs()


def reset() -> None:
    """Tests only: start again from the seeded state."""
    metadata.drop_all(engine)
    init()


def seed() -> None:
    """Insert the organisation, roles, permissions, domain packs and Organisation set when missing.

    Existing rows are never overwritten, so an Admin's edits to a pack survive restarts.
    """
    with transaction() as conn:
        _insert_access_control(conn)
        _insert_defaults(conn, "system")


def _insert_access_control(conn: sa.Connection) -> None:
    """A role's permissions are written when the role is first created, so later changes to them
    survive restarts. Admin alone is topped up, so a permission added in a new version reaches it.
    """
    if not conn.scalar(sa.select(organisations_table.c.id).limit(1)):
        conn.execute(organisations_table.insert().values(name=ORGANISATION_NAME))
    codes = set(conn.scalars(sa.select(permissions_table.c.code)))
    for code, description in PERMISSIONS.items():
        if code not in codes:
            conn.execute(permissions_table.insert().values(code=code, description=description))
    ids = dict(conn.execute(sa.select(permissions_table.c.code, permissions_table.c.id)).all())
    for name, (description, granted) in DEFAULT_ROLES.items():
        role_id = conn.scalar(sa.select(roles_table.c.id).where(roles_table.c.name == name))
        new = role_id is None
        if new:
            role_id = conn.execute(roles_table.insert().values(
                name=name, description=description)).inserted_primary_key[0]
        if not new and name != "Admin":
            continue
        have = set(conn.scalars(sa.select(role_permissions_table.c.permission_id)
                                .where(role_permissions_table.c.role_id == role_id)))
        for code in granted:
            if ids[code] not in have:
                conn.execute(role_permissions_table.insert().values(role_id=role_id, permission_id=ids[code]))


def restore_defaults(actor: str) -> None:
    """Drop every stored rule set and insert the original packs and the empty Organisation set.

    Rules are shared and testers change them, so this puts the demo back. It is one transaction,
    so nobody sees a half-empty list. Saved runs and users are kept.
    """
    with transaction() as conn:
        conn.execute(rule_sets_table.delete())
        _insert_defaults(conn, actor)


def _insert_defaults(conn: sa.Connection, actor: str) -> None:
    defaults = [(i, load_packs()[pack_id].model_dump(mode="json")) for i, pack_id in enumerate(PACK_IDS)]
    defaults.append((len(PACK_IDS), ORGANISATION_SET))
    existing = set(conn.scalars(sa.select(rule_sets_table.c.id)))
    for position, data in defaults:
        if data["id"] not in existing:
            rule_set = RuleSet.model_validate({**data, "updated_by": actor, "updated_at": iso(utcnow())})
            conn.execute(rule_sets_table.insert().values(
                id=rule_set.id, position=position, builtin=True, **_columns(rule_set)))


def _columns(rule_set: RuleSet) -> dict:
    data = rule_set.model_dump(mode="json")
    if len(json.dumps(data)) > MAX_RULE_SET_BYTES:
        raise StoreError(f"The rule set is too large (over {MAX_RULE_SET_BYTES // 1024} KB). "
                         "Split it or remove rejected proposals.", 413)
    return {"name": rule_set.name, "layer": rule_set.layer, "active": rule_set.active, "data": data,
            "updated_by": rule_set.updated_by, "updated_at": utcnow()}


def _load(data: dict) -> RuleSet | None:
    """Validate a stored rule set; one that no longer validates is skipped and logged, not served."""
    try:
        return RuleSet.model_validate(data)
    except ValidationError:
        log.error("Stored rule set %r no longer validates and is skipped", data.get("id"))
        return None


def list_rule_sets() -> list[RuleSet]:
    with transaction() as conn:
        rows = conn.execute(sa.select(rule_sets_table.c.data).order_by(
            rule_sets_table.c.position, rule_sets_table.c.id)).scalars().all()
    return [rs for rs in map(_load, rows) if rs is not None]


def get_rule_set(set_id: str) -> RuleSet:
    with transaction() as conn:
        data = conn.scalar(sa.select(rule_sets_table.c.data).where(rule_sets_table.c.id == set_id))
    rule_set = _load(data) if data is not None else None
    if rule_set is None:
        raise StoreError(f"There is no rule set '{set_id}'.", 404)
    return rule_set


def create_rule_set(rule_set: RuleSet) -> RuleSet:
    with transaction() as conn:
        if conn.scalar(sa.select(rule_sets_table.c.id).where(rule_sets_table.c.id == rule_set.id)):
            raise StoreError(f"A rule set with the id '{rule_set.id}' already exists.", 409)
        conn.execute(rule_sets_table.insert().values(id=rule_set.id, position=100, builtin=False,
                                                     **_columns(rule_set)))
    return rule_set


def update_rule_set(set_id: str, change: Callable[[RuleSet], RuleSet]) -> RuleSet:
    """Read, change and write one rule set in a single transaction.

    The row is locked (`FOR UPDATE` on Postgres) so an Analyst's proposal and an Admin's
    approval at the same moment cannot overwrite each other. The changed set is validated
    again with the full model before it is written.
    """
    with transaction() as conn:
        data = conn.scalar(sa.select(rule_sets_table.c.data)
                           .where(rule_sets_table.c.id == set_id).with_for_update())
        current = _load(data) if data is not None else None
        if current is None:
            raise StoreError(f"There is no rule set '{set_id}'.", 404)
        try:
            changed = RuleSet.model_validate(change(current).model_dump(mode="json"))
        except ValidationError as exc:
            # e.g. a proposal that would make the set exceed 200 rules
            raise StoreError(f"The change would make the rule set invalid: {exc.errors()[0]['msg']}.", 422) from None
        if changed.id != set_id:
            raise StoreError("The rule set id cannot be changed.", 400)
        conn.execute(rule_sets_table.update().where(rule_sets_table.c.id == set_id).values(**_columns(changed)))
    return changed


def stored_result(result: dict) -> dict:
    """What a run keeps: the result without the cleaned CSV and with only the first routed rows."""
    rows = result["routing"]["rows"]
    return {
        **result,
        "cleaned": {k: v for k, v in result["cleaned"].items() if k != "csv"},
        "routing": {**result["routing"], "rows": rows[:STORED_ROWS], "rows_with_issues": len(rows),
                    "rows_stored": min(len(rows), STORED_ROWS)},
    }


def save_run(result: dict, run_by: str) -> dict:
    """Store a run and return its id and dates; expired and surplus runs are removed in the same step."""
    created = utcnow()
    with transaction() as conn:
        run_id = conn.execute(runs_table.insert().values(
            created_at=created, run_by=run_by, rule_set_ids=[rs["id"] for rs in result["rule_sets"]],
            score=result["score"], rows=result["file"]["rows"], result=stored_result(result),
        )).inserted_primary_key[0]
    purge_runs()
    return {"id": run_id, "created_at": iso(created), "kept_until": iso(created + RUN_RETENTION)}


def purge_runs(now: datetime | None = None) -> int:
    """Delete runs older than 7 days, then all but the newest MAX_RUNS. Returns how many went."""
    cutoff = (now or utcnow()) - RUN_RETENTION
    with transaction() as conn:
        removed = conn.execute(runs_table.delete().where(runs_table.c.created_at < cutoff)).rowcount
        keep_from = conn.scalar(sa.select(runs_table.c.id).order_by(runs_table.c.id.desc())
                                .offset(MAX_RUNS).limit(1))
        if keep_from is not None:
            removed += conn.execute(runs_table.delete().where(runs_table.c.id <= keep_from)).rowcount
    return removed


def _summary(row) -> dict:
    return {"id": row.id, "created_at": iso(row.created_at), "kept_until": iso(row.created_at + RUN_RETENTION),
            "run_by": row.run_by, "rule_set_ids": row.rule_set_ids, "score": row.score, "rows": row.rows}


def list_runs(limit: int = 50) -> list[dict]:
    """Newest first, summaries only; runs past their 7 days are never returned, even before a purge."""
    cutoff = utcnow() - RUN_RETENTION
    columns = [c for c in runs_table.c if c.name != "result"]
    with transaction() as conn:
        rows = conn.execute(sa.select(*columns).where(runs_table.c.created_at >= cutoff)
                            .order_by(runs_table.c.id.desc()).limit(limit)).all()
    return [_summary(r) for r in rows]


def get_run(run_id: int) -> tuple[dict, dict]:
    """(summary, stored result) of one run that is still within its 7 days."""
    cutoff = utcnow() - RUN_RETENTION
    with transaction() as conn:
        row = conn.execute(sa.select(runs_table).where(
            runs_table.c.id == run_id, runs_table.c.created_at >= cutoff)).first()
    if row is None:
        raise StoreError(f"There is no run {run_id} (runs are kept for 7 days).", 404)
    return _summary(row), row.result
