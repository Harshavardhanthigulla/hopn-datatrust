"""Data-quality checks for one uploaded CSV, computed in memory.

The checks are deliberately simple so that every deduction can be explained
to a non-technical visitor: completeness, exact duplicates, validity,
consistency and (approximate) fuzzy duplicates.
"""

from __future__ import annotations

import csv
import io
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timezone
from difflib import SequenceMatcher

import pandas as pd

from .rules import RuleSet, describe, evaluate, route_for

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 200
MAX_CELLS = 1_000_000
RULES_VERSION = "2.0"
# Seconds from the start of a check after which further rules are skipped. The browser gives up
# after 120 s, and at 0.1 CPU the base checks on the largest file alone took about 100 s.
CHECK_TIME_BUDGET = 90.0
# Do not accidentally reject a valid file because csv's default field cap is smaller.
csv.field_size_limit(MAX_BYTES)

# Treated as "no value". Kept short on purpose: words like "none" can be real data.
MISSING_TOKENS = {"", "null", "n/a"}

# The only date formats we accept. Anything else is invalid rather than guessed.
SUPPORTED_DATE_FORMATS = (
    "YYYY-MM-DD (ISO 8601)",
    "DD.MM.YYYY",
    "DD Mon YYYY, e.g. 05 Dec 2026",
    "DD/MM/YYYY or MM/DD/YYYY, only with one distinct valid calendar reading",
)

# (code, check name, unit, maximum points, rate at which the maximum is reached).
# The caps add up to 100, so the score can reach 0 but never go below it.
# Fuzzy matches are only suspicions, so they carry the smallest cap.
SCORING = (
    ("MISSING_VALUES", "Completeness", "cells missing", 30, 0.10),
    ("EXACT_DUPLICATES", "Exact duplicates", "rows repeated", 20, 0.05),
    ("INVALID_VALUES", "Validity", "values invalid", 30, 0.05),
    ("INCONSISTENT_VALUES", "Consistency", "values inconsistent", 15, 0.10),
    ("FUZZY_DUPLICATES", "Suspected duplicates", "rows look like near-duplicates", 5, 0.05),
)

ROUTES = ("Pass", "Pass with flag", "Quarantine", "Reject")  # least to most severe
EXPORT_COLUMNS = ["_row", "_route"]  # added to the cleaned download
EXPORT_ROUTES = ROUTES[:2]  # the only routes a cleaned download contains
RESERVED = "The column names {} are reserved for the results. Please rename them."

ISSUES = {
    "EMPTY_ROW": ("Reject", "The row has no values at all."),
    "EXACT_DUPLICATE": ("Reject", "The row is an exact copy of an earlier row."),
    "INVALID_EMAIL": ("Quarantine", "The value is not a valid email address."),
    "INVALID_DATE": ("Quarantine", "The value is not a real date in a supported format."),
    "INVALID_NUMBER": ("Quarantine", "The value is not a number."),
    "FUZZY_DUPLICATE": ("Pass with flag", "Similar text suggests a possible duplicate; human review is needed."),
    "MISSING_VALUE": ("Pass with flag", "A value is missing."),
    "INCONSISTENT_FORMAT": ("Pass with flag", "The value is spelled differently from the rest of the column."),
    "AMBIGUOUS_DATE": ("Pass with flag", "The date could be read as DD/MM or MM/DD, so it was not converted."),
}

# Layer 1 (Base) rule names, shown next to each finding like the names of Layer 2 and 3 rules.
BASE_NAMES = {
    "EMPTY_ROW": "No empty records", "EXACT_DUPLICATE": "No exact duplicate rows",
    "INVALID_EMAIL": "Valid email format", "INVALID_DATE": "Valid date format",
    "INVALID_NUMBER": "Valid number format", "FUZZY_DUPLICATE": "No suspected duplicates",
    "MISSING_VALUE": "Values are present", "INCONSISTENT_FORMAT": "Consistent spelling",
    "AMBIGUOUS_DATE": "Unambiguous dates",
}
# Base severities follow the Phase 1 routes, so the Base layer behaves exactly as before.
SEVERITY_OF_ROUTE = {"Reject": "Critical", "Quarantine": "Critical", "Pass with flag": "Warning", "Pass": "Info"}

# Layers 2 and 3 each add one deduction line: min(cap, cap x weighted rate / full_at).
# Weighted rate = (Critical failures + 0.5 x Warning failures) / cells checked; Info costs nothing.
LAYER_SCORING = {"Domain": ("DOMAIN_RULES", "Domain rules", 15, 0.05),
                 "Organisation": ("ORGANISATION_RULES", "Organisation rules", 15, 0.05)}
SEVERITY_WEIGHT = {"Critical": 1.0, "Warning": 0.5, "Info": 0.0}
MAX_FINDINGS = 100  # findings returned with examples; every rule still appears in rule_results

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
NUMBER_RE = re.compile(r"^[+-]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?$")
ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
DOT_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
MON_RE = re.compile(r"^(\d{1,2}) ([A-Za-z]+) (\d{4})$")
SLASH_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH_NAMES = {"january", "february", "march", "april", "may", "june", "july",
               "august", "september", "october", "november", "december"}

NUMBER_HINTS = {"amount", "price", "total", "quantity", "qty", "cost", "balance", "revenue", "salary", "age", "score"}
# Identifier and code columns are case-sensitive by nature, so they are never "normalised".
ID_HINTS = {"id", "code", "sku", "ref", "reference", "key", "iban", "isbn",
            "bic", "vat", "gtin", "ean", "kvnr", "icd10"}
FUZZY_HINTS = ("name", "company", "organisation", "organization", "customer", "supplier", "vendor")
# Columns that point to another party (as in a transaction log), where the same name repeats on purpose.
REFERENCE_HINTS = {"counterparty", "payee", "payer", "beneficiary", "debtor", "creditor", "sender", "recipient"}


class QualityError(ValueError):
    """A problem with the uploaded file that the visitor can fix, with an HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def is_missing(value: str) -> bool:
    """Blank and placeholder values all mean "unknown", so they are counted together."""
    return value.strip().casefold() in MISSING_TOKENS


def parse_date(value: str) -> tuple[str, str | None]:
    """Return ("valid", iso), ("ambiguous", None) or ("invalid", None).

    Only a few explicit formats are accepted so that we never silently guess:
    03/04/2026 could be March or April, so it is reported as ambiguous.
    """
    v = value.strip()
    if m := ISO_RE.match(v):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := DOT_RE.match(v):
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
    elif m := MON_RE.match(v):
        word = m[2].lower()
        if word not in MONTHS and word not in MONTH_NAMES:
            return "invalid", None
        d, mo, y = int(m[1]), MONTHS.index(word[:3]) + 1, int(m[3])
    elif m := SLASH_RE.match(v):
        # Try both DD/MM and MM/DD and keep the readings that are real calendar dates.
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        readings = set()
        for d, mo in ((a, b), (b, a)):
            try:
                readings.add(date(y, mo, d).isoformat())
            except ValueError:
                pass
        if len(readings) > 1:
            return "ambiguous", None  # e.g. 03/04/2026; 03/03/2026 reads the same both ways
        return ("valid", readings.pop()) if readings else ("invalid", None)
    else:
        return "invalid", None
    try:
        return "valid", date(y, mo, d).isoformat()
    except ValueError:
        return "invalid", None


TYPE_CHECKS = {
    "email": lambda v: bool(EMAIL_RE.match(v)),
    "date": lambda v: parse_date(v)[0] != "invalid",
    "number": lambda v: bool(NUMBER_RE.match(v)),
}


def name_hint(column: str) -> tuple[str | None, bool]:
    """Return the type a column name suggests and whether that hint is strong.

    "email" or "date" in a name states the intent explicitly, so it is trusted even when
    most values are broken (otherwise a fully broken email column would score 100).
    Number words like "total" or "score" are vaguer, so they only lower the bar.
    """
    tokens = set(re.split(r"[^a-z0-9]+", column.lower())) - {""}
    if "email" in re.sub(r"[^a-z0-9]", "", column.lower()) or "mail" in tokens:
        return "email", True
    if tokens & {"date", "dob", "birthday"}:
        return "date", True
    if tokens & NUMBER_HINTS:
        return "number", False
    return None, False


def infer_type(column: str, values: list[str]) -> tuple[str, str]:
    """Pick email, date, number or text for a column, with the reason shown to the user.

    A strong name hint decides on its own; a weak one needs 50% of values to match;
    without a hint we require 80%, so an uncertain column stays "text" and is never
    flagged as invalid by mistake.
    """
    if not values:
        return "text", "no values to inspect"
    hint, strong = name_hint(column)
    shares = {t: sum(check(v) for v in values) / len(values) for t, check in TYPE_CHECKS.items()}
    if hint and (strong or shares[hint] >= 0.5):
        return hint, f"column name says {hint}; {shares[hint]:.0%} of values match"
    for t in ("email", "date", "number"):
        if shares[t] >= 0.8:
            return t, f"{shares[t]:.0%} of values look like {t}s"
    return "text", "no type matched at least 80% of values"


def normalise_text(value: str) -> str:
    """Case, punctuation and spacing rarely change meaning in names, so ignore them when comparing."""
    return " ".join(re.sub(r"[^\w\s]", "", value.casefold()).split())


def read_csv(raw: bytes) -> tuple[pd.DataFrame, str, list[str]]:
    """Turn bytes into a DataFrame of strings, or raise an error the visitor can act on.

    Returns the data, the delimiter and any columns that were ignored. Our own cleaned
    download starts with `_row` and `_route`; those are dropped so it can be checked
    again. The names stay reserved everywhere else, so results never overwrite real data.

    Everything is read as text so that identifiers like 00123 keep their leading zeros.
    Rows are parsed with the csv module and checked against the header width first:
    Pandas would otherwise quietly treat an extra value as an index and shift the data.
    Blank lines carry no record and are skipped; a row of only delimiters (",,") is kept
    and later rejected as an empty record.
    """
    if len(raw) > MAX_BYTES:
        raise QualityError("The file is larger than 5 MB. Please upload a smaller file.", 413)
    if not raw.strip():
        raise QualityError("The file is empty.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise QualityError("The file is not UTF-8 text. Save it as 'CSV UTF-8' and try again.")
    if "\x00" in text:
        raise QualityError("This looks like a binary file, not a CSV.")
    try:
        delimiter = csv.Sniffer().sniff("\n".join(text.splitlines()[:20]), delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next((row for row in reader if row), None)
    except csv.Error as exc:
        raise QualityError(f"Invalid CSV header: {exc}")
    if header is None:
        raise QualityError("The file has no header row.")
    header = [h.strip() for h in header]
    width = len(header)
    ignored = header[:2] if width > 2 and header[:2] == EXPORT_COLUMNS else []
    header = header[len(ignored):]
    if len(header) > MAX_COLUMNS:
        raise QualityError(f"The file exceeds the {MAX_COLUMNS:,}-column limit.", 413)
    if any(not h for h in header):
        raise QualityError("Every column needs a name in the header row.")
    if len(set(header)) != len(header):
        dupes = sorted({h for h in header if header.count(h) > 1})
        raise QualityError(f"Column names must be unique; repeated: {', '.join(dupes)}.")
    if reserved := sorted(set(header) & set(EXPORT_COLUMNS)):
        raise QualityError(RESERVED.format(", ".join(reserved)))
    rows = []
    try:
        for row in reader:
            if not row:
                continue
            if len(row) != width:
                raise QualityError(f"Line {reader.line_num} has {len(row)} values but the header has {width}. "
                                   "Fix the row widths and upload again.")
            if ignored:
                # Only values we could have written ourselves; anything else is the visitor's data.
                if not (row[0].strip().isdigit() and row[1].strip() in EXPORT_ROUTES):
                    raise QualityError(RESERVED.format(", ".join(ignored)))
                row = row[len(ignored):]
            if len(rows) >= MAX_ROWS:
                raise QualityError(f"The file exceeds the {MAX_ROWS:,}-row limit.", 413)
            if (len(rows) + 1) * len(header) > MAX_CELLS:
                raise QualityError(f"The file exceeds the {MAX_CELLS:,}-cell limit (data rows times columns).", 413)
            rows.append(row)
    except csv.Error as exc:
        raise QualityError(f"The file could not be read as CSV (line {reader.line_num}): {exc}")
    if not rows:
        raise QualityError("The file has a header row but no data rows.")
    return pd.DataFrame(rows, columns=header), delimiter, ignored


def find_fuzzy_column(columns: list[str], types: dict[str, str], data: dict[str, list[str]]) -> tuple[str | None, str]:
    """Names and companies are where near-duplicates usually hide, so prefer those columns.

    Identifier columns (supplier_id, kvnr, gtin…) are never used: codes that differ by one
    character are different records, not spelling variants. Columns that refer to another
    party (counterparty_name, payee…) are not used either: in a transaction log the same
    counterparty repeats on purpose, so a repeat is not a duplicate record.
    """
    text_cols = [c for c in columns if types[c] == "text"
                 and not set(re.split(r"[^a-z0-9]+", c.lower())) & (ID_HINTS | REFERENCE_HINTS)]
    for c in text_cols:
        if any(h in c.lower() for h in FUZZY_HINTS):
            return c, "column name suggests a name or company"
    best, best_ratio = None, 0.0
    for c in text_cols:
        values = [v for v in data[c] if not is_missing(v)]
        ratio = len(set(values)) / len(values) if values else 0
        if ratio >= 0.8 and ratio > best_ratio:
            best, best_ratio = c, ratio
    return (best, "the most distinct text column") if best else (None, "no suitable text column")


def fuzzy_pairs(values: list[str], skip: set[int], threshold: float = 0.90) -> tuple[list[dict], int]:
    """Find near-identical values by comparing each sorted value with its next 5 neighbours.

    Comparing every pair would be quadratic and too slow for 5 MB files; sorting puts
    most similar spellings next to each other. It can miss matches, so it is advisory.
    Returns the pairs (the later row is the suspected duplicate) and the rows assessed.
    """
    items = sorted((normalise_text(v), i) for i, v in enumerate(values)
                   if i not in skip and not is_missing(v) and 4 <= len(normalise_text(v)) <= 60)
    pairs, flagged = [], set()
    sm = SequenceMatcher(autojunk=False)
    for k, (a, i) in enumerate(items):
        sm.set_seq2(a)  # difflib caches work on seq2, so reuse it across the 5 neighbours
        for b, j in items[k + 1:k + 6]:
            # Cheap bounds first: lengths alone can rule out a 90% match.
            if 2 * min(len(a), len(b)) / (len(a) + len(b)) < threshold:
                continue
            if a == b:
                ratio = 1.0
            else:
                sm.set_seq1(b)
                if sm.quick_ratio() < threshold:
                    continue
                ratio = sm.ratio()
            first, later = min(i, j), max(i, j)
            if ratio >= threshold and later not in flagged:
                flagged.add(later)
                pairs.append({"row": later + 1, "matches_row": first + 1, "value": values[later],
                              "matches_value": values[first], "similarity": round(ratio, 2)})
    return sorted(pairs, key=lambda p: p["row"]), len(items)


def consistency_groups(values: list[str]) -> dict[str, str] | None:
    """Return the canonical spelling per value for short categorical columns, else None.

    Free text and identifiers have too many distinct values for "spelled differently"
    to mean anything, so only columns with few, short, repeated values are checked.
    The most common spelling is treated as the canonical one.
    """
    present = [v.strip() for v in values if not is_missing(v)]
    groups: dict[str, Counter] = defaultdict(Counter)
    for v in present:
        groups[v.casefold()][v] += 1
    if (len(present) < 5 or len(groups) > 50 or len(groups) > 0.5 * len(present)
            or max(len(v) for v in present) > 40):
        return None
    return {key: counter.most_common(1)[0][0] for key, counter in groups.items()}


def deduction(code: str, check: str, unit: str, max_points: float, full_at: float,
              count: int, denominator: int) -> dict:
    """Points grow linearly with the problem rate and reach the cap at `full_at`.

    A check with nothing to assess is "Not assessed" and costs nothing, so a file
    is never punished for lacking, say, a date column.
    """
    if denominator == 0:
        return {"code": code, "check": check, "assessed": False, "count": 0, "denominator": 0,
                "rate": 0.0, "points": 0.0, "max_points": max_points,
                "text": f"{code}: not assessed (nothing eligible)"}
    rate = count / denominator
    points = round(min(max_points, max_points * rate / full_at), 1)
    return {"code": code, "check": check, "assessed": True, "count": count, "denominator": denominator,
            "rate": round(rate, 4), "points": points, "max_points": max_points,
            "text": f"{code}: {count} / {denominator} {unit} → −{points} points"}


def layer_deduction(layer: str, set_names: list[str], critical: int, warning: int, evaluated: int) -> dict:
    """One explained line per rule layer, so Domain and Organisation rules never hide inside Base."""
    code, check, max_points, full_at = LAYER_SCORING[layer]
    check = f"{check} ({', '.join(set_names)})"
    base = {"code": code, "check": check, "layer": layer, "max_points": max_points,
            "critical": critical, "warning": warning}
    if evaluated == 0:
        return {**base, "assessed": False, "count": 0, "denominator": 0, "rate": 0.0, "points": 0.0,
                "text": f"{code}: not assessed (no rule could be applied to this file)"}
    rate = (critical * SEVERITY_WEIGHT["Critical"] + warning * SEVERITY_WEIGHT["Warning"]) / evaluated
    points = round(min(max_points, max_points * rate / full_at), 1)
    return {**base, "assessed": True, "count": critical + warning, "denominator": evaluated,
            "rate": round(rate, 4), "points": points,
            "text": f"{code}: {critical} critical + {warning} warning of {evaluated} values checked → −{points} points"}


def final_score(deductions: list[dict]) -> float:
    """100 minus the rounded deductions. With rule layers the lines can exceed 100, so floor at 0."""
    return max(0.0, round(100 - sum(d["points"] for d in deductions), 1))


def analyse(raw: bytes, rule_sets: Iterable[RuleSet | dict] = (), today: date | None = None) -> dict:
    """Run Layer 1 (Base), then each selected rule set's active rules, and return one result.

    `today` is only for rules like "not older than N days"; tests pass a fixed date.
    Inactive rule sets and rules that are not active (proposed, inactive, rejected) are ignored,
    so a proposal can never affect a result before an Admin approves it.
    """
    deadline = time.monotonic() + CHECK_TIME_BUDGET
    rule_sets = [rs if isinstance(rs, RuleSet) else RuleSet.model_validate(rs) for rs in rule_sets]
    rule_sets = [rs for rs in rule_sets if rs.active]
    today = today or datetime.now(timezone.utc).date()
    df, delimiter, ignored_columns = read_csv(raw)
    columns = [str(c) for c in df.columns]
    data = {c: df[col].astype(str).tolist() for c, col in zip(columns, df.columns)}
    n = len(df)
    reasons: list[list[dict]] = [[] for _ in range(n)]

    samples: dict[tuple, dict[int, str]] = defaultdict(dict)
    shared_reasons: dict[tuple, dict] = {}

    def add(i: int, code: str, column: str | None, detail: str, matches_row: int | None = None) -> None:
        """Share repeated reason objects and keep descriptive text only for issue examples."""
        key = (code, column, matches_row)
        if key not in shared_reasons:
            shared_reasons[key] = {"code": code, "column": column}
            if matches_row is not None:
                shared_reasons[key]["matches_row"] = matches_row
        reasons[i].append(shared_reasons[key])
        examples = samples[(code, column)]
        if len(examples) < 3:
            examples[i] = detail

    # Completeness and fully empty rows.
    missing = {c: [is_missing(v) for v in data[c]] for c in columns}
    empty_rows = {i for i in range(n) if all(missing[c][i] for c in columns)}
    for i in sorted(empty_rows):
        add(i, "EMPTY_ROW", None, "all values are empty")
    missing_cells = sum(sum(m) for m in missing.values())
    for c in columns:
        for i, m in enumerate(missing[c]):
            if m and i not in empty_rows:
                add(i, "MISSING_VALUE", c, "value is missing")

    # Exact duplicates: keep the first occurrence, flag the later copies.
    seen: dict[tuple, int] = {}
    duplicate_rows = set()
    for i, row in enumerate(zip(*(data[c] for c in columns))):
        if i in empty_rows:
            continue
        if row in seen:
            duplicate_rows.add(i)
            add(i, "EXACT_DUPLICATE", None, f"same as row {seen[row] + 1}", seen[row] + 1)
        else:
            seen[row] = i

    # Validity on columns with a detected type.
    types, type_reasons = {}, {}
    for c in columns:
        types[c], type_reasons[c] = infer_type(c, [v.strip() for v in data[c] if not is_missing(v)])
    invalid_count = typed_cells = 0
    for c in columns:
        if types[c] == "text":
            continue
        for i, v in enumerate(data[c]):
            if missing[c][i]:
                continue
            typed_cells += 1
            if types[c] == "date":
                status, _ = parse_date(v)
                if status == "ambiguous":
                    add(i, "AMBIGUOUS_DATE", c, f"'{v.strip()}' could be DD/MM or MM/DD")
                    continue
                ok = status == "valid"
            else:
                ok = TYPE_CHECKS[types[c]](v.strip())
            if not ok:
                invalid_count += 1
                add(i, f"INVALID_{types[c].upper()}", c, f"'{v}' is not a valid {types[c]}")

    # Fuzzy duplicates on a name-like column (advisory, small deduction).
    fuzzy_col, fuzzy_reason = find_fuzzy_column(columns, types, data)
    pairs, fuzzy_rows_assessed = ([], 0)
    if fuzzy_col:
        pairs, fuzzy_rows_assessed = fuzzy_pairs(data[fuzzy_col], empty_rows | duplicate_rows)
        for p in pairs:
            add(p["row"] - 1, "FUZZY_DUPLICATE", fuzzy_col,
                f"'{p['value']}' is {p['similarity']:.0%} similar to row {p['matches_row']} ('{p['matches_value']}')", p["matches_row"])

    # Consistency: surrounding whitespace and case variants in categorical text columns.
    canonical: dict[str, dict[str, str]] = {}
    inconsistent_count = consistency_cells = 0
    for c in columns:
        if types[c] != "text" or c == fuzzy_col or set(re.split(r"[^a-z0-9]+", c.lower())) & ID_HINTS:
            continue
        groups = consistency_groups(data[c])
        if groups is None:
            continue
        canonical[c] = groups
        for i, v in enumerate(data[c]):
            if missing[c][i]:
                continue
            consistency_cells += 1
            target = groups[v.strip().casefold()]
            if v != v.strip():
                problem = "has surrounding spaces"
            elif v != target:
                problem = f"differs from the usual spelling '{target}'"
            else:
                continue
            inconsistent_count += 1
            add(i, "INCONSISTENT_FORMAT", c, f"'{v}' {problem}")

    # Every finding code carries its rule name, layer, severity, focus, route and explanation.
    meta = {code: {"rule_name": BASE_NAMES[code], "layer": "Base", "severity": SEVERITY_OF_ROUTE[route],
                   "focus": "General", "route": route, "explanation": explanation, "rule_set": None}
            for code, (route, explanation) in ISSUES.items()}

    # Layers 2 and 3: each active rule of each selected rule set, in order.
    rule_results = []
    layer_totals: dict[str, dict] = {}
    for rs in rule_sets:
        totals = layer_totals.setdefault(rs.layer, {"names": [], "critical": 0, "warning": 0, "evaluated": 0})
        totals["names"].append(rs.name)
        for rule in rs.rules:
            if rule.status != "active":
                continue
            code = f"{rs.id}:{rule.id}"
            route = route_for(rule)
            explanation = rule.description or describe(rule.check)
            meta[code] = {"rule_name": rule.name, "layer": rs.layer, "severity": rule.severity,
                          "focus": rule.focus, "route": route, "explanation": explanation, "rule_set": rs.name}
            if time.monotonic() > deadline:
                not_assessed, column, failures, evaluated = "skipped: the time limit for this check was reached", None, {}, 0
            else:
                not_assessed, column, failures, evaluated = evaluate(
                    rule.check, data, is_missing, parse_date, today, deadline=deadline)
            for i, detail in failures.items():
                add(i, code, column, detail)
            if rule.severity in ("Critical", "Warning"):
                totals[rule.severity.lower()] += len(failures)
            totals["evaluated"] += evaluated
            rule_results.append({
                "code": code, "rule_set": rs.name, "rule_name": rule.name, "layer": rs.layer,
                "severity": rule.severity, "focus": rule.focus, "route": route, "explanation": explanation,
                "status": "not_assessed" if not_assessed else ("failed" if failures else "passed"),
                "not_assessed_reason": not_assessed, "rows_affected": len(failures), "values_checked": evaluated,
            })

    # Score: 100 minus the rounded deductions, so the displayed numbers always add up.
    counts = {
        "MISSING_VALUES": (missing_cells, n * len(columns)),
        "EXACT_DUPLICATES": (len(duplicate_rows), n),
        "INVALID_VALUES": (invalid_count, typed_cells),
        "INCONSISTENT_VALUES": (inconsistent_count, consistency_cells),
        "FUZZY_DUPLICATES": (len(pairs), fuzzy_rows_assessed),
    }
    deductions = [{**deduction(code, check, unit, cap, full_at, *counts[code]), "layer": "Base"}
                  for code, check, unit, cap, full_at in SCORING]
    deductions += [layer_deduction(layer, t["names"], t["critical"], t["warning"], t["evaluated"])
                   for layer, t in layer_totals.items()]
    score = final_score(deductions)

    # Routing: the most severe issue on a row decides its route.
    routes = [max((meta[r["code"]]["route"] for r in rs), key=ROUTES.index, default="Pass") for rs in reasons]
    rows = [{"row": i + 1, "route": routes[i], "reasons": reasons[i]} for i in range(n) if reasons[i]]

    # Findings: one per rule and column, ranked by route severity x rows affected, with up to 3 examples.
    grouped: dict[tuple, list[int]] = defaultdict(list)
    for i, rs in enumerate(reasons):
        for key in dict.fromkeys((r["code"], r["column"]) for r in rs):
            grouped[key].append(i)
    findings = []
    for (code, column), idx in grouped.items():
        m = meta[code]
        findings.append({
            "code": code, "column": column, "route": m["route"], "explanation": m["explanation"],
            "rule_name": m["rule_name"], "layer": m["layer"], "severity": m["severity"], "focus": m["focus"],
            "rule_set": m["rule_set"],
            "rows_affected": len(idx), "rank_score": ROUTES.index(m["route"]) * len(idx),
            "examples": [{"row": i + 1,
                          "detail": samples[(code, column)][i],
                          "values": {c: data[c][i] for c in columns}} for i in idx[:3]],
        })
    findings.sort(key=lambda t: (-t["rank_score"], -t["rows_affected"], t["code"]))

    cleaned_csv, kept = build_cleaned(columns, data, types, canonical, routes, delimiter)

    return {
        "rules_version": RULES_VERSION,
        "limits": {"bytes": MAX_BYTES, "rows": MAX_ROWS, "columns": MAX_COLUMNS, "cells": MAX_CELLS},
        "reason_codes": {code: m["explanation"] for code, m in meta.items()},
        "finding_codes": meta,
        "rule_sets": [{"id": rs.id, "name": rs.name, "layer": rs.layer} for rs in rule_sets],
        "rule_results": rule_results,
        "file": {"rows": n, "columns": len(columns), "delimiter": delimiter, "ignored_columns": ignored_columns},
        "score": score,
        "deductions": deductions,
        "columns": [{"name": c, "type": types[c], "type_reason": type_reasons[c],
                     "filled": n - sum(missing[c]), "missing": sum(missing[c]),
                     "completeness": round(100 * (n - sum(missing[c])) / n, 1),
                     "consistency_checked": c in canonical} for c in columns],
        "fuzzy": {"column": fuzzy_col, "column_reason": fuzzy_reason, "threshold": 0.9,
                  "rows_assessed": fuzzy_rows_assessed, "pairs": pairs[:50], "pair_count": len(pairs)},
        "top_issues": findings[:10],
        "findings": findings[:MAX_FINDINGS],
        "findings_total": len(findings),
        "routing": {"default_route": "Pass", "summary": {r: routes.count(r) for r in ROUTES}, "rows": rows},
        "cleaned": {"rows_kept": kept, "rows_excluded": n - kept, "csv": cleaned_csv},
        "supported_date_formats": list(SUPPORTED_DATE_FORMATS),
    }


def build_cleaned(columns: list[str], data: dict[str, list[str]], types: dict[str, str],
                  canonical: dict[str, dict[str, str]], routes: list[str], delimiter: str) -> tuple[str, int]:
    """Keep Pass and Pass-with-flag rows and apply only safe fixes.

    We trim spaces, turn placeholders into empty cells, convert unambiguous dates to
    ISO and use the usual spelling in categorical columns. Preserve the separator,
    include a UTF-8 BOM, and escape formula-like text for spreadsheet applications.
    """
    keep = [i for i, r in enumerate(routes) if r in ("Pass", "Pass with flag")]
    out = {"_row": [i + 1 for i in keep], "_route": [routes[i] for i in keep]}
    for c in columns:
        cleaned = []
        for i in keep:
            v = "" if is_missing(data[c][i]) else data[c][i].strip()
            if v and types[c] == "date":
                status, iso = parse_date(v)
                v = iso if status == "valid" else v
            elif v and c in canonical:
                v = canonical[c].get(v.casefold(), v)
            cleaned.append(spreadsheet_safe(v))
        out[c] = cleaned
    return "\ufeff" + pd.DataFrame(out).to_csv(index=False, sep=delimiter,
                                               header=[spreadsheet_safe(c) for c in out]), len(keep)


def spreadsheet_safe(value: str) -> str:
    """Escape formula-like text without changing ordinary signed numeric literals."""
    candidate = value.lstrip()
    if candidate.startswith(("=", "+", "-", "@")) and not NUMBER_RE.fullmatch(candidate):
        return "'" + value
    return value
