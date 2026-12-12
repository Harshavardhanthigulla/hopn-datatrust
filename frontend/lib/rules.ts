// Rules as the API stores them, plus the pure functions behind the no-code rule builder.
export type Severity = "Info" | "Warning" | "Critical";
export type Focus = "General" | "Finance" | "Operations";
export type RuleStatus = "proposed" | "active" | "inactive" | "rejected";
export type Operator = "<" | "<=" | "==" | ">=" | ">";
export type SimpleCheck =
  | { type: "not_empty"; column: string }
  | { type: "allowed_values"; column: string; values: string[]; case_sensitive?: boolean }
  | { type: "number_range"; column: string; min?: number | null; max?: number | null }
  | { type: "max_age_days"; column: string; days: number }
  | { type: "pattern"; column: string; pattern: string }
  | { type: "compare"; column: string; operator: Operator; other_column: string; value_type?: "date" | "number" };
export type Check = SimpleCheck | { type: "conditional"; if_column: string; if_values: string[]; then: SimpleCheck };
export type Rule = {
  id: string; name: string; description: string; check: Check; severity: Severity; on_critical: "Quarantine" | "Reject";
  focus: Focus; status: RuleStatus; proposed_by: string | null; approved_by: string | null;
};
export type RuleSet = {
  id: string; name: string; layer: "Domain" | "Organisation"; description: string; active: boolean; rules: Rule[];
  updated_by: string | null; updated_at: string | null;
};

export const RULE_TYPES: { type: SimpleCheck["type"]; label: string; help: string }[] = [
  { type: "not_empty", label: "Must not be empty", help: "Every row needs a value in this column." },
  { type: "allowed_values", label: "Must be in a list", help: "Only the values you list are accepted." },
  { type: "number_range", label: "Must be a number in a range", help: "Set a minimum, a maximum or both." },
  { type: "max_age_days", label: "Date must not be older than…", help: "Counts back from today." },
  { type: "pattern", label: "Must match a format", help: "Pick a common format, or write your own pattern." },
  { type: "compare", label: "Compare with another column", help: "For example: end date on or after start date." },
];

/** Ready-made formats, so nobody has to know regular expressions. */
export const PATTERN_PRESETS = [
  { label: "5 digits (German postcode)", pattern: "\\d{5}" },
  { label: "Email address", pattern: "[^@\\s]+@[^@\\s]+\\.[A-Za-z]{2,}" },
  { label: "German IBAN (DE + 20 digits)", pattern: "DE\\d{20}" },
  { label: "Digits only", pattern: "\\d+" },
  { label: "2 letters, dash, 4 digits (AB-1234)", pattern: "[A-Z]{2}-\\d{4}" },
];

const WORDS: Record<Operator, [date: string, number: string]> = {
  "<": ["before", "less than"], "<=": ["on or before", "at most"], "==": ["the same as", "equal to"],
  ">=": ["on or after", "at least"], ">": ["after", "greater than"],
};
export const OPERATORS = Object.keys(WORDS) as Operator[];
export const operatorWord = (operator: Operator, type: "date" | "number" = "date") => WORDS[operator][type === "date" ? 0 : 1];

/** One plain sentence for a rule, like describe() in the API, but with the name of a known format instead of its pattern. */
export function describeCheck(check: Check): string {
  switch (check.type) {
    case "conditional": return `If ${check.if_column} is ${check.if_values.join(" or ")}: ${describeCheck(check.then)}`;
    case "not_empty": return `${check.column} must not be empty.`;
    case "allowed_values": return `${check.column} must be one of: ${check.values.slice(0, 8).join(", ")}${check.values.length > 8 ? " …" : ""}.`;
    case "number_range": {
      const min = check.min ?? null, max = check.max ?? null;
      if (min !== null && max !== null) return `${check.column} must be a number from ${min} to ${max}.`;
      return min !== null ? `${check.column} must be a number of at least ${min}.` : `${check.column} must be a number of at most ${max}.`;
    }
    case "max_age_days": return `${check.column} must not be older than ${check.days} days.`;
    case "compare": return `${check.column} must be ${operatorWord(check.operator, check.value_type)} ${check.other_column}.`;
    case "pattern": {
      const preset = PATTERN_PRESETS.find(known => known.pattern === check.pattern);
      return preset ? `${check.column} must have this format: ${preset.label}.` : `${check.column} must match the pattern ${check.pattern}.`;
    }
  }
}

/** Everything the builder form holds. Numbers stay text until the rule is built, so typing is never corrected mid-way. */
export type Draft = {
  name: string; description: string; type: SimpleCheck["type"]; column: string;
  values: string; caseSensitive: boolean; min: string; max: string; days: string; pattern: string;
  operator: Operator; otherColumn: string; valueType: "date" | "number";
  conditional: boolean; ifColumn: string; ifValues: string;
  severity: Severity; onCritical: "Quarantine" | "Reject"; focus: Focus;
};
export const emptyDraft: Draft = {
  name: "", description: "", type: "not_empty", column: "", values: "", caseSensitive: false, min: "", max: "", days: "",
  pattern: PATTERN_PRESETS[0].pattern, operator: ">=", otherColumn: "", valueType: "date",
  conditional: false, ifColumn: "", ifValues: "", severity: "Warning", onCritical: "Quarantine", focus: "General",
};

/** One value per line, so values may contain commas. Blank lines and repeats are dropped. */
export const listOf = (text: string) => [...new Set(text.split("\n").map(v => v.trim()).filter(Boolean))];

export type DraftErrors = Partial<Record<keyof Draft, string>>;

/** Build the check, or say what is missing per field. The server validates everything again. */
export function buildCheck(draft: Draft): { check: Check | null; errors: DraftErrors } {
  const errors: DraftErrors = {};
  const column = draft.column.trim();
  if (!column) errors.column = "Enter the column name as it appears in the CSV header.";
  let then: SimpleCheck;
  switch (draft.type) {
    case "not_empty": then = { type: "not_empty", column }; break;
    case "allowed_values": {
      const values = listOf(draft.values);
      if (!values.length) errors.values = "Enter at least one allowed value.";
      if (values.length > 500) errors.values = "Use at most 500 values.";
      then = { type: "allowed_values", column, values, case_sensitive: draft.caseSensitive }; break;
    }
    case "number_range": {
      const read = (field: "min" | "max") => {
        const text = draft[field].trim();
        if (!text) return null;
        const value = Number(text);
        if (!Number.isFinite(value)) errors[field] = "Enter a number, with a dot for decimals (for example 1000.50).";
        return value;
      };
      const min = read("min"), max = read("max");
      if (min === null && max === null) errors.min = "Enter a minimum, a maximum or both.";
      else if (min !== null && max !== null && min > max) errors.max = "The maximum must not be below the minimum.";
      then = { type: "number_range", column, min, max }; break;
    }
    case "max_age_days": {
      const days = Number(draft.days.trim() || NaN);
      if (!Number.isInteger(days) || days < 1 || days > 36500) errors.days = "Enter a whole number of days from 1 to 36,500.";
      then = { type: "max_age_days", column, days }; break;
    }
    case "pattern":
      if (!draft.pattern) errors.pattern = "Choose a format or enter a pattern.";
      then = { type: "pattern", column, pattern: draft.pattern }; break;
    case "compare": {
      const other = draft.otherColumn.trim();
      if (!other) errors.otherColumn = "Enter the column to compare with.";
      then = { type: "compare", column, operator: draft.operator, other_column: other, value_type: draft.valueType }; break;
    }
  }
  let check: Check = then;
  if (draft.conditional) {
    const values = listOf(draft.ifValues);
    if (!draft.ifColumn.trim()) errors.ifColumn = "Enter the column the condition looks at.";
    if (!values.length) errors.ifValues = "Enter at least one value.";
    check = { type: "conditional", if_column: draft.ifColumn.trim(), if_values: values, then };
  }
  return { check: Object.keys(errors).length ? null : check, errors };
}

/** Fill the form from a stored rule, so editing starts from exactly what is saved. */
export function draftFrom(rule: Rule): Draft {
  const conditional = rule.check.type === "conditional" ? rule.check : null;
  const check = rule.check.type === "conditional" ? rule.check.then : rule.check;
  const text = (value: number | null | undefined) => value === null || value === undefined ? "" : String(value);
  return {
    ...emptyDraft, name: rule.name, description: rule.description, severity: rule.severity, onCritical: rule.on_critical, focus: rule.focus,
    type: check.type, column: check.column,
    ...(check.type === "allowed_values" && { values: check.values.join("\n"), caseSensitive: check.case_sensitive ?? false }),
    ...(check.type === "number_range" && { min: text(check.min), max: text(check.max) }),
    ...(check.type === "max_age_days" && { days: String(check.days) }),
    ...(check.type === "pattern" && { pattern: check.pattern }),
    ...(check.type === "compare" && { operator: check.operator, otherColumn: check.other_column, valueType: check.value_type ?? "date" }),
    ...(conditional && { conditional: true, ifColumn: conditional.if_column, ifValues: conditional.if_values.join("\n") }),
  };
}

/** A readable id from the name (the API needs lower-case letters, digits and dashes), unique in the set. */
export function makeId(name: string, taken: string[]): string {
  const base = name.toLowerCase().replaceAll("ä", "ae").replaceAll("ö", "oe").replaceAll("ü", "ue").replaceAll("ß", "ss")
    .normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/, "") || "rule";
  let id = base;
  for (let n = 2; taken.includes(id); n++) id = `${base}-${n}`;
  return id;
}
