"""Rule layers 2 and 3: rules defined as data, validated, then applied to the uploaded file.

A rule is plain JSON (so it can be exported, imported and reviewed) made of two parts:
who-cares metadata (name, severity, focus, status) and a `check` that says what to test.
Every check type is small and deterministic, so each failure can be explained in one line.
"""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Severity = Literal["Info", "Warning", "Critical"]
Focus = Literal["General", "Finance", "Operations"]
Status = Literal["proposed", "active", "inactive", "rejected"]
Layer = Literal["Domain", "Organisation"]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,49}$")]
Column = Annotated[str, Field(min_length=1, max_length=200)]

MAX_PATTERN = 200  # user-supplied patterns stay short
MAX_VALUE_FOR_PATTERN = 1000  # longer values fail without running the pattern
MAX_OPEN_REPEATS = 3  # `+`, `*` and `{n,}` allowed per pattern; each extra one multiplies the worst-case time by the value length
PATTERN_TIME_LIMIT = 5.0  # seconds one pattern rule may spend on a file before it stops as "not assessed"

try:  # the standard library's own regex parser (private module, stable in the pinned Python 3.13)
    from re import _parser as _sre_parse
except ImportError:  # pragma: no cover - older Pythons
    import sre_parse as _sre_parse  # type: ignore[no-redef]
NUMBER_RE = re.compile(r"^[+-]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?$")


class _Check(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NotEmpty(_Check):
    """The column must have a value in every row."""
    type: Literal["not_empty"]
    column: Column


class AllowedValues(_Check):
    """The value must be one of a fixed list (case-insensitive unless stated)."""
    type: Literal["allowed_values"]
    column: Column
    values: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(min_length=1, max_length=500)
    case_sensitive: bool = False


class NumberRange(_Check):
    """The value must be a number within the bounds (either bound may be left out)."""
    type: Literal["number_range"]
    column: Column
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _bounds(self) -> "NumberRange":
        if self.min is None and self.max is None:
            raise ValueError("number_range needs a min, a max or both")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("number_range min must not be greater than max")
        return self


class MaxAgeDays(_Check):
    """The date must not be older than N days before today."""
    type: Literal["max_age_days"]
    column: Column
    days: int = Field(ge=1, le=36500)


class Pattern(_Check):
    """The whole value must match a regular expression."""
    type: Literal["pattern"]
    column: Column
    pattern: str = Field(min_length=1, max_length=MAX_PATTERN)

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"pattern is not a valid regular expression: {exc}") from None
        problem = risky_pattern(value)
        if problem:
            raise ValueError(f"pattern could be very slow on some values ({problem}); please simplify it")
        return value


def risky_pattern(pattern: str) -> str | None:
    """Refuse the regex shapes that make Python's backtracking matcher take exponential time.

    Patterns come from users from Stage 4 on, and Python's `re` cannot be stopped mid-match,
    so one bad pattern such as `(a+)+$` could block the single analysis slot for minutes.
    Catastrophic backtracking needs a repeated group whose inside can match the same text
    in more than one way: a variable-length repeat or an alternation inside a repeat. Those
    are refused, as are back-references. Fixed-length repeats such as `(\\d{2}){3}` and
    optional groups such as `(\\.\\d{1,2})?` stay allowed, which covers identifier formats.

    Separately, `a*a*a*a*a*b` has no nested repeat but still takes n^5 steps, so the number of
    open-ended repeats is capped (measured: 4 of them took 0.9 s on 300 characters, 5 took 42 s).
    Returns a short reason, or None if the pattern is safe to run.
    """
    open_repeats = 0

    def walk(items, in_loop: bool) -> str | None:
        nonlocal open_repeats
        for op, av in items:
            name = str(op)
            if name.startswith("GROUPREF"):
                return "back-references are not supported"
            if name.endswith("REPEAT"):
                low, high, body = av
                if high == _sre_parse.MAXREPEAT:
                    open_repeats += 1
                if in_loop and low != high:
                    return "a repeat inside a repeated group"
                found = walk(body, in_loop or high > 1)
            elif name == "BRANCH":
                if in_loop:
                    return "alternatives (|) inside a repeated group"
                found = next((r for b in av[1] if (r := walk(b, in_loop))), None)
            elif name == "SUBPATTERN":
                found = walk(av[-1], in_loop)
            elif name in ("ASSERT", "ASSERT_NOT"):
                found = walk(av[1], in_loop)
            elif name == "ATOMIC_GROUP":
                found = walk(av, in_loop)
            else:
                found = None
            if found:
                return found
        return None

    found = walk(_sre_parse.parse(pattern), False)
    if found is None and open_repeats > MAX_OPEN_REPEATS:
        return f"more than {MAX_OPEN_REPEATS} open-ended repeats (+, * or {{n,}})"
    return found


class Compare(_Check):
    """Cross-field rule between two columns, read as dates or numbers.

    Example: discharge_date must be on or after admission_date. Rows where either value
    is empty or cannot be read are skipped: Base already reports those.
    """
    type: Literal["compare"]
    column: Column
    operator: Literal["<", "<=", "==", ">=", ">"]
    other_column: Column
    value_type: Literal["date", "number"] = "date"


SimpleCheck = Annotated[Union[NotEmpty, AllowedValues, NumberRange, MaxAgeDays, Pattern, Compare],
                        Field(discriminator="type")]


class Conditional(_Check):
    """Cross-field rule: only rows where `if_column` has one of `if_values` must pass `then`.

    Example: if country is DE, the postcode must match five digits.
    """
    type: Literal["conditional"]
    if_column: Column
    if_values: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(min_length=1, max_length=100)
    then: SimpleCheck


Check = Annotated[Union[NotEmpty, AllowedValues, NumberRange, MaxAgeDays, Pattern, Compare, Conditional],
                  Field(discriminator="type")]
OPERATORS = {"<": ("before", "less than"), "<=": ("on or before", "at most"), "==": ("the same as", "equal to"),
             ">=": ("on or after", "at least"), ">": ("after", "greater than")}
COMPARE = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b,
           ">=": lambda a, b: a >= b, ">": lambda a, b: a > b}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Slug
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    check: Check
    severity: Severity = "Warning"
    on_critical: Literal["Quarantine", "Reject"] = "Quarantine"
    focus: Focus = "General"
    status: Status = "active"
    proposed_by: str | None = None
    approved_by: str | None = None


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Slug
    name: str = Field(min_length=1, max_length=120)
    layer: Layer
    description: str = Field(default="", max_length=500)
    active: bool = True
    rules: list[Rule] = Field(default_factory=list, max_length=200)
    updated_by: str | None = None
    updated_at: str | None = None

    @field_validator("rules")
    @classmethod
    def _unique_ids(cls, rules: list[Rule]) -> list[Rule]:
        ids = [r.id for r in rules]
        if len(set(ids)) != len(ids):
            raise ValueError(f"rule ids must be unique in a rule set; repeated: {sorted({i for i in ids if ids.count(i) > 1})}")
        return rules


def route_for(rule: Rule) -> str:
    """Critical rules stop the row (Quarantine or Reject); Warnings flag it; Info only reports."""
    if rule.severity == "Critical":
        return rule.on_critical
    return "Pass with flag" if rule.severity == "Warning" else "Pass"


def describe(check: Check) -> str:
    """One plain sentence for the rule, shown next to its findings."""
    if isinstance(check, Conditional):
        return f"If {check.if_column} is {' or '.join(check.if_values)}: {describe(check.then)}"
    if isinstance(check, NotEmpty):
        return f"{check.column} must not be empty."
    if isinstance(check, AllowedValues):
        shown = ", ".join(check.values[:8]) + (" …" if len(check.values) > 8 else "")
        return f"{check.column} must be one of: {shown}."
    if isinstance(check, NumberRange):
        if check.min is not None and check.max is not None:
            return f"{check.column} must be a number from {check.min:g} to {check.max:g}."
        return (f"{check.column} must be a number of at least {check.min:g}." if check.min is not None
                else f"{check.column} must be a number of at most {check.max:g}.")
    if isinstance(check, MaxAgeDays):
        return f"{check.column} must not be older than {check.days} days."
    if isinstance(check, Compare):
        word = OPERATORS[check.operator][0 if check.value_type == "date" else 1]
        return f"{check.column} must be {word} {check.other_column}."
    return f"{check.column} must match the pattern {check.pattern}."


def resolve_column(name: str, columns: list[str]) -> str | None:
    """Exact column name first; otherwise a unique case-insensitive match, so packs fit common headers."""
    if name in columns:
        return name
    matches = [c for c in columns if c.strip().casefold() == name.strip().casefold()]
    return matches[0] if len(matches) == 1 else None


def evaluate(check: Check, data: dict[str, list[str]], is_missing, parse_date, today: date,
             rows: range | list[int] | None = None, deadline: float = float("inf")) -> tuple[str | None, str | None, dict[int, str], int]:
    """Apply one check. Returns (not_assessed_reason, column, failures {row index: detail}, cells evaluated).

    A rule whose column is not in the file is "not assessed" rather than failed: the
    file may simply be a different kind of data. Empty values are skipped by every
    check except not_empty, so a missing value is reported once, not by every rule.
    """
    columns = list(data)
    n = len(next(iter(data.values()))) if data else 0
    rows = range(n) if rows is None else rows

    if isinstance(check, Conditional):
        if_col = resolve_column(check.if_column, columns)
        if if_col is None:
            return f"column '{check.if_column}' is not in the file", None, {}, 0
        wanted = {v.strip().casefold() for v in check.if_values}
        subset = [i for i in rows if data[if_col][i].strip().casefold() in wanted]
        reason, col, failures, evaluated = evaluate(check.then, data, is_missing, parse_date, today, subset, deadline)
        failures = {i: f"{if_col} is '{data[if_col][i].strip()}', so {d}" for i, d in failures.items()}
        return reason, col, failures, evaluated

    col = resolve_column(check.column, columns)
    if col is None:
        return f"column '{check.column}' is not in the file", None, {}, 0
    values = data[col]
    failures: dict[int, str] = {}
    evaluated = 0

    if isinstance(check, NotEmpty):
        for i in rows:
            evaluated += 1
            if is_missing(values[i]):
                failures[i] = f"{col} is empty"
        return None, col, failures, evaluated

    if isinstance(check, Compare):
        other = resolve_column(check.other_column, columns)
        if other is None:
            return f"column '{check.other_column}' is not in the file", None, {}, 0
        word = OPERATORS[check.operator][0 if check.value_type == "date" else 1]
        for i in rows:
            a, b = values[i].strip(), data[other][i].strip()
            if is_missing(a) or is_missing(b):
                continue
            if check.value_type == "date":
                (sa, ia), (sb, ib) = parse_date(a), parse_date(b)
                if sa != "valid" or sb != "valid":
                    continue
                left, right = ia, ib  # ISO strings compare in calendar order
            else:
                if not (NUMBER_RE.match(a) and NUMBER_RE.match(b)):
                    continue
                left, right = float(a.replace(",", "")), float(b.replace(",", ""))
            evaluated += 1
            if not COMPARE[check.operator](left, right):
                failures[i] = f"'{a}' in {col} is not {word} '{b}' in {other}"
        return None, col, failures, evaluated

    allowed = None
    if isinstance(check, AllowedValues):
        allowed = {v.strip() if check.case_sensitive else v.strip().casefold() for v in check.values}
    pattern = re.compile(check.pattern) if isinstance(check, Pattern) else None
    pattern_deadline = time.monotonic() + PATTERN_TIME_LIMIT

    for i in rows:
        if pattern is not None and time.monotonic() > deadline:
            return "skipped: the time limit for this check was reached", None, {}, 0
        if pattern is not None and time.monotonic() > pattern_deadline:
            # A second line of defence after risky_pattern(): stop rather than hold the slot.
            return (f"the pattern took longer than {PATTERN_TIME_LIMIT:g} s on this file; please simplify it",
                    None, {}, 0)
        raw = values[i]
        if is_missing(raw):
            continue
        v = raw.strip()
        if isinstance(check, AllowedValues):
            evaluated += 1
            if (v if check.case_sensitive else v.casefold()) not in allowed:
                failures[i] = f"'{v}' is not an allowed value for {col}"
        elif isinstance(check, NumberRange):
            evaluated += 1
            if not NUMBER_RE.match(v):
                failures[i] = f"'{v}' in {col} is not a number"
                continue
            number = float(v.replace(",", ""))
            if check.min is not None and number < check.min:
                failures[i] = f"{v} in {col} is below the minimum {check.min:g}"
            elif check.max is not None and number > check.max:
                failures[i] = f"{v} in {col} is above the maximum {check.max:g}"
        elif isinstance(check, MaxAgeDays):
            status, iso = parse_date(v)
            if status == "ambiguous":
                continue  # Base already flags it; its age cannot be known without guessing
            evaluated += 1
            if status != "valid":
                failures[i] = f"'{v}' in {col} is not a date in a supported format"
                continue
            age = (today - date.fromisoformat(iso)).days
            if age > check.days:
                failures[i] = f"'{v}' in {col} is {age} days old (limit {check.days})"
        else:  # Pattern
            evaluated += 1
            if len(v) > MAX_VALUE_FOR_PATTERN or not pattern.fullmatch(v):
                failures[i] = f"'{v[:80]}' in {col} does not match the required pattern"
    return None, col, failures, evaluated
