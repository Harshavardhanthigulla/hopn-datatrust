"""Rule management (Admin), rule proposals (Analyst and Admin) and run history (every role).

Who did what is always taken from the signed-in account, never from the request body: a
proposal is saved as `proposed` whatever status it was sent with, and only an Admin's
approval (or an Admin's own edit) can make a rule active. Every write goes through
`db.update_rule_set`, which locks the row and validates the whole rule set again.
"""

from __future__ import annotations

from typing import Annotated, Callable, Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, model_validator

from . import db
from .auth import Account, require
from .rules import Focus, Rule, RuleSet, Severity
from .views import filter_for_focus

NO_STORE = {"Cache-Control": "no-store"}
SLUG = r"^[a-z0-9][a-z0-9_-]{0,49}$"
SetId = Annotated[str, Path(pattern=SLUG, description="Rule set id, e.g. supplier")]
RuleId = Annotated[str, Path(pattern=SLUG, description="Rule id within the set")]
Reader = Annotated[Account, Depends(require("view_results"))]
Proposer = Annotated[Account, Depends(require("propose_rules"))]
Admin = Annotated[Account, Depends(require("manage_rules"))]


def no_store(response: Response) -> None:
    """Rules and results are only for signed-in users, so no browser or proxy may cache them."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api", dependencies=[Depends(no_store)])


def _now() -> str:
    return db.iso(db.utcnow())


def _content(rule: Rule) -> dict:
    """Everything about a rule except who proposed or approved it."""
    return rule.model_dump(mode="json", exclude={"proposed_by", "approved_by"})


def stamp_rule(rule: Rule, prev: Rule | None, admin: Account) -> Rule:
    """Set the who-fields of one rule an Admin writes; values for them in the body are ignored.

    `proposed_by` is kept from the stored rule (or the Admin, for a new proposal); a rule that
    is active after the write counts as approved by this Admin if it is new, newly active or changed.
    """
    proposed_by = prev.proposed_by if prev else (admin.username if rule.status == "proposed" else None)
    approved_by = prev.approved_by if prev else None
    if rule.status == "active" and (prev is None or _content(prev) != _content(rule)):
        approved_by = admin.username
    return rule.model_copy(update={"proposed_by": proposed_by, "approved_by": approved_by})


def stamp(new: RuleSet, old: RuleSet | None, admin: Account) -> RuleSet:
    """Set the who-fields of an Admin's full write (create, replace, import) on the server."""
    before = {r.id: r for r in old.rules} if old else {}
    rules = [stamp_rule(rule, before.get(rule.id), admin) for rule in new.rules]
    return new.model_copy(update={"rules": rules, "updated_by": admin.username, "updated_at": _now()})


def _dump(rule_set: RuleSet) -> dict:
    return rule_set.model_dump(mode="json")


# ---------- reading and export: every role ----------

@router.get("/rule-sets")
def list_rule_sets(_: Reader) -> dict:
    """Every rule set with its rules, including proposals, so each role can see what a check applies."""
    return {"rule_sets": [_dump(rs) for rs in db.list_rule_sets()]}


@router.get("/rule-sets/{set_id}")
def get_rule_set(set_id: SetId, _: Reader) -> dict:
    return _dump(db.get_rule_set(set_id))


@router.get("/rule-sets/{set_id}/export")
def export_rule_set(set_id: SetId, _: Reader) -> JSONResponse:
    """The rule set as a JSON file, in exactly the shape the import accepts."""
    return JSONResponse(_dump(db.get_rule_set(set_id)), headers={
        **NO_STORE, "Content-Disposition": f'attachment; filename="hopn-rules-{set_id}.json"'})


# ---------- rule set management: Admin ----------

@router.post("/rule-sets", status_code=201)
def create_rule_set(rule_set: RuleSet, admin: Admin) -> dict:
    """A new rule set, e.g. a second set of Organisation rules."""
    return _dump(db.create_rule_set(stamp(rule_set, None, admin)))


@router.post("/rule-sets/import")
def import_rule_set(rule_set: RuleSet, response: Response, admin: Admin,
                    replace: Annotated[bool, Query(description="Overwrite a rule set with the same id")] = False) -> dict:
    """Import an exported rule set. The body is validated like any rule set; a bad file gets 422 with the reason."""
    try:
        saved = db.create_rule_set(stamp(rule_set, None, admin))
        response.status_code = 201
    except db.StoreError as exc:
        if exc.status != 409:
            raise
        if not replace:
            raise db.StoreError(f"A rule set with the id '{rule_set.id}' already exists. "
                                "Import with replace=true to overwrite it.", 409) from None
        saved = db.update_rule_set(rule_set.id, lambda old: stamp(rule_set, old, admin))
    return _dump(saved)


@router.post("/rule-sets/reset")
def reset_rule_sets(admin: Admin) -> dict:
    """Restore the four original packs and an empty Organisation set; removes every other rule set."""
    db.restore_defaults(admin.username)
    return {"rule_sets": [_dump(rs) for rs in db.list_rule_sets()]}


@router.put("/rule-sets/{set_id}")
def replace_rule_set(set_id: SetId, rule_set: RuleSet, admin: Admin) -> dict:
    """Replace a rule set (name, description, rules, statuses, severities) in one step."""
    if rule_set.id != set_id:
        raise db.StoreError("The id in the body must match the rule set being edited.", 400)
    return _dump(db.update_rule_set(set_id, lambda old: stamp(rule_set, old, admin)))


def _set_active(set_id: str, admin: Account, active: bool) -> dict:
    return _dump(db.update_rule_set(set_id, lambda old: old.model_copy(
        update={"active": active, "updated_by": admin.username, "updated_at": _now()})))


@router.post("/rule-sets/{set_id}/activate")
def activate_rule_set(set_id: SetId, admin: Admin) -> dict:
    return _set_active(set_id, admin, True)


@router.post("/rule-sets/{set_id}/deactivate")
def deactivate_rule_set(set_id: SetId, admin: Admin) -> dict:
    """An inactive rule set cannot be chosen for a check until it is activated again."""
    return _set_active(set_id, admin, False)


# ---------- single rules ----------

def _change_rule(set_id: str, rule_id: str, actor: Account, apply: Callable[[Rule], Rule]) -> dict:
    """Change one rule inside its set, in one locked transaction."""
    def change(old: RuleSet) -> RuleSet:
        position = next((i for i, r in enumerate(old.rules) if r.id == rule_id), None)
        if position is None:
            raise db.StoreError(f"There is no rule '{rule_id}' in the rule set '{set_id}'.", 404)
        rules = list(old.rules)
        rules[position] = apply(rules[position])
        return old.model_copy(update={"rules": rules, "updated_by": actor.username, "updated_at": _now()})
    saved = db.update_rule_set(set_id, change)
    return next(r for r in saved.rules if r.id == rule_id).model_dump(mode="json")


class RuleChange(BaseModel):
    """What an Admin can change on a rule without rewriting it: severity, Critical route, focus, on/off."""
    model_config = ConfigDict(extra="forbid")
    severity: Severity | None = None
    on_critical: Literal["Quarantine", "Reject"] | None = None
    focus: Focus | None = None
    status: Literal["active", "inactive"] | None = None

    @model_validator(mode="after")
    def _something(self) -> "RuleChange":
        if all(v is None for v in (self.severity, self.on_critical, self.focus, self.status)):
            raise ValueError("send at least one of severity, on_critical, focus or status")
        return self


@router.patch("/rule-sets/{set_id}/rules/{rule_id}")
def change_rule(set_id: SetId, rule_id: RuleId, change: RuleChange, admin: Admin) -> dict:
    """Set severity, Critical route, focus, or switch an approved rule on or off (Admin)."""
    def apply(rule: Rule) -> Rule:
        if change.status and rule.status in ("proposed", "rejected"):
            raise db.StoreError(f"This rule is {rule.status}: use approve or reject for proposals.", 409)
        updated = rule.model_copy(update=change.model_dump(exclude_none=True))
        if updated.status == "active" and _content(updated) != _content(rule):
            updated = updated.model_copy(update={"approved_by": admin.username})
        return updated
    return _change_rule(set_id, rule_id, admin, apply)


@router.put("/rule-sets/{set_id}/rules/{rule_id}")
def edit_rule(set_id: SetId, rule_id: RuleId, rule: Rule, admin: Admin) -> dict:
    """Edit one rule (Admin). Its status stays as stored: use approve, reject or the on/off change for that.

    Editing a single rule, rather than sending the whole set back, means a proposal that
    arrived while the Admin's page was open is never overwritten.
    """
    if rule.id != rule_id:
        raise db.StoreError("The id in the body must match the rule being edited.", 400)
    return _change_rule(set_id, rule_id, admin, lambda prev: stamp_rule(
        rule.model_copy(update={"status": prev.status}), prev, admin))


@router.delete("/rule-sets/{set_id}/rules/{rule_id}")
def delete_rule(set_id: SetId, rule_id: RuleId, admin: Admin) -> dict:
    """Remove one rule, e.g. an old rejected proposal (Admin). Saved runs keep their results."""
    def change(old: RuleSet) -> RuleSet:
        rules = [r for r in old.rules if r.id != rule_id]
        if len(rules) == len(old.rules):
            raise db.StoreError(f"There is no rule '{rule_id}' in the rule set '{set_id}'.", 404)
        return old.model_copy(update={"rules": rules, "updated_by": admin.username, "updated_at": _now()})
    return _dump(db.update_rule_set(set_id, change))


def _add_rule(set_id: str, rule: Rule, actor: Account) -> dict:
    def change(old: RuleSet) -> RuleSet:
        if any(r.id == rule.id for r in old.rules):
            raise db.StoreError(f"A rule with the id '{rule.id}' already exists in '{set_id}'. Choose another id.", 409)
        return old.model_copy(update={"rules": [*old.rules, rule], "updated_by": actor.username, "updated_at": _now()})
    saved = db.update_rule_set(set_id, change)
    return next(r for r in saved.rules if r.id == rule.id).model_dump(mode="json")


@router.post("/rule-sets/{set_id}/rules", status_code=201)
def add_rule(set_id: SetId, rule: Rule, admin: Admin) -> dict:
    """Add a rule directly (Admin); it applies from the next check unless it is sent as inactive."""
    return _add_rule(set_id, stamp_rule(rule, None, admin), admin)


@router.post("/rule-sets/{set_id}/proposals", status_code=201)
def propose_rule(set_id: SetId, rule: Rule, proposer: Proposer) -> dict:
    """Add a rule as a proposal. It is inactive and does not affect any check until an Admin approves it."""
    return _add_rule(set_id, rule.model_copy(update={
        "status": "proposed", "proposed_by": proposer.username, "approved_by": None}), proposer)


def _decide(set_id: str, rule_id: str, admin: Account, status: Literal["active", "rejected"]) -> dict:
    def apply(rule: Rule) -> Rule:
        if rule.status != "proposed":
            raise db.StoreError(f"Only proposed rules can be approved or rejected; this one is {rule.status}.", 409)
        return rule.model_copy(update={"status": status, "approved_by": admin.username if status == "active" else None})
    return _change_rule(set_id, rule_id, admin, apply)


@router.post("/rule-sets/{set_id}/rules/{rule_id}/approve")
def approve_rule(set_id: SetId, rule_id: RuleId, admin: Admin) -> dict:
    """Make a proposed rule active (Admin only); it applies from the next check."""
    return _decide(set_id, rule_id, admin, "active")


@router.post("/rule-sets/{set_id}/rules/{rule_id}/reject")
def reject_rule(set_id: SetId, rule_id: RuleId, admin: Admin) -> dict:
    """Keep the proposal for the record but never run it (Admin only)."""
    return _decide(set_id, rule_id, admin, "rejected")


# ---------- run history: every role ----------

@router.get("/runs")
def list_runs(_: Reader, limit: Annotated[int, Query(ge=1, le=100)] = 50) -> dict:
    """Recent checks, newest first. Every run is kept for 7 days, then deleted."""
    return {"runs": db.list_runs(limit), "kept_days": db.RUN_RETENTION.days}


@router.get("/runs/{run_id}")
def get_run(run_id: Annotated[int, Path(ge=1, le=2**31 - 1)], reader: Reader) -> dict:
    """One stored result, limited to the reader's focus exactly like a live check."""
    summary, result = db.get_run(run_id)
    return {**filter_for_focus(result, reader.focus), "run": summary}
