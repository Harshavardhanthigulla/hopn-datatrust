"use client";
import { useEffect, useRef, useState } from "react";
import type { FormEvent, InputHTMLAttributes } from "react";
import { buildCheck, describeCheck, draftFrom, emptyDraft, makeId, OPERATORS, operatorWord, PATTERN_PRESETS, RULE_TYPES } from "../../lib/rules";
import type { Draft, DraftErrors, Rule } from "../../lib/rules";

export type FormMode = "add" | "propose" | "edit";
type Props = {
  mode: FormMode; rule?: Rule; takenIds: string[];
  onSave: (rule: Omit<Rule, "status" | "proposed_by" | "approved_by">) => Promise<void>; onCancel: () => void;
};
type TextField = "name" | "column" | "min" | "max" | "days" | "otherColumn" | "ifColumn" | "pattern" | "description";
const titles: Record<FormMode, string> = { add: "Add a rule", propose: "Propose a rule", edit: "Edit the rule" };

/** The no-code rule builder: pick a type, fill in its fields, read the sentence it makes. */
export default function RuleForm({ mode, rule, takenIds, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<Draft>(rule ? draftFrom(rule) : emptyDraft);
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);

  const set = <K extends keyof Draft>(name: K, value: Draft[K]) => setDraft(current => ({ ...current, [name]: value }));
  const { check, errors } = buildCheck(draft);
  const problems: DraftErrors = { ...(!draft.name.trim() && { name: "Give the rule a short name." }), ...errors };
  const ownPattern = !PATTERN_PRESETS.some(preset => preset.pattern === draft.pattern);

  async function submit(event: FormEvent) {
    event.preventDefault(); setTried(true);
    if (busy) return;
    if (!check || Object.keys(problems).length) {
      requestAnimationFrame(() => form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
      return;
    }
    setBusy(true);
    try {
      await onSave({ id: rule?.id ?? makeId(draft.name, takenIds), name: draft.name.trim(), description: draft.description.trim(), check,
        severity: draft.severity, on_critical: draft.onCritical, focus: draft.focus });
    } finally { setBusy(false); }
  }

  /** Links a field to its error text, which appears after the first attempt to save. */
  const invalid = (name: keyof Draft) => ({ "aria-invalid": tried && !!problems[name], "aria-describedby": tried && problems[name] ? `rule-${name}-error` : undefined });
  const problem = (name: keyof Draft) => tried && problems[name] && <p className="field-error" id={`rule-${name}-error`}>{problems[name]}</p>;
  const text = (name: TextField, label: string, extra: InputHTMLAttributes<HTMLInputElement> = {}) => <div>
    <label htmlFor={`rule-${name}`}>{label}</label>
    <input id={`rule-${name}`} value={draft[name]} maxLength={200} autoComplete="off" {...invalid(name)} onChange={event => set(name, event.target.value)} {...extra} />{problem(name)}</div>;
  const lines = (name: "values" | "ifValues", label: string, rows: number) => <div>
    <label htmlFor={`rule-${name}`}>{label} <span>(one per line)</span></label>
    <textarea id={`rule-${name}`} rows={rows} value={draft[name]} {...invalid(name)} onChange={event => set(name, event.target.value)} />{problem(name)}</div>;

  return <form className="rule-form" ref={form} onSubmit={submit} noValidate aria-labelledby="rule-form-title">
    <h3 id="rule-form-title" ref={heading} tabIndex={-1}>{titles[mode]}</h3>
    {mode === "propose" && <p className="small">Your proposal is saved as inactive. It applies to checks only after an Admin approves it.</p>}
    <div className="form-two">{text("name", "Rule name", { maxLength: 120, placeholder: "Cost centre is required" })}
      <div><label htmlFor="rule-type">What should the rule check?</label>
        <select id="rule-type" value={draft.type} onChange={event => set("type", event.target.value as Draft["type"])}>{RULE_TYPES.map(option => <option key={option.type} value={option.type}>{option.label}</option>)}</select>
        <p className="small">{RULE_TYPES.find(option => option.type === draft.type)?.help}</p></div></div>
    <div className="form-two">{text("column", "Column", { placeholder: "cost_centre" })}
      {draft.type === "max_age_days" && text("days", "Number of days", { inputMode: "numeric", placeholder: "365" })}
      {draft.type === "pattern" && <div><label htmlFor="rule-preset">Format</label>
        <select id="rule-preset" value={ownPattern ? "own" : draft.pattern} onChange={event => set("pattern", event.target.value === "own" ? "" : event.target.value)}>{PATTERN_PRESETS.map(preset => <option key={preset.label} value={preset.pattern}>{preset.label}</option>)}<option value="own">My own pattern…</option></select></div>}
      {draft.type === "compare" && <div><label htmlFor="rule-valueType">Compare as</label>
        <select id="rule-valueType" value={draft.valueType} onChange={event => set("valueType", event.target.value as Draft["valueType"])}><option value="date">Dates</option><option value="number">Numbers</option></select></div>}</div>
    {draft.type === "pattern" && ownPattern && text("pattern", "Your pattern (regular expression for the whole value)", { spellCheck: false })}
    {draft.type === "number_range" && <div className="form-two">{text("min", "Minimum", { inputMode: "decimal" })}{text("max", "Maximum", { inputMode: "decimal" })}</div>}
    {draft.type === "allowed_values" && <div>{lines("values", "Allowed values", 4)}
      <label className="check"><input type="checkbox" checked={draft.caseSensitive} onChange={event => set("caseSensitive", event.target.checked)} /> Upper and lower case must match exactly</label></div>}
    {draft.type === "compare" && <div className="form-two"><div><label htmlFor="rule-operator">The first column must be</label>
      <select id="rule-operator" value={draft.operator} onChange={event => set("operator", event.target.value as Draft["operator"])}>{OPERATORS.map(operator => <option key={operator} value={operator}>{operatorWord(operator, draft.valueType)}</option>)}</select></div>{text("otherColumn", "Other column")}</div>}
    <label className="check"><input type="checkbox" checked={draft.conditional} onChange={event => set("conditional", event.target.checked)} /> Only check rows where another column has a certain value</label>
    {draft.conditional && <div className="form-two">{text("ifColumn", "When this column", { placeholder: "country" })}{lines("ifValues", "has one of these values", 2)}</div>}
    <div className="form-two"><div><label htmlFor="rule-severity">Severity</label>
      <select id="rule-severity" value={draft.severity} onChange={event => set("severity", event.target.value as Draft["severity"])}><option value="Info">Info: report only</option><option value="Warning">Warning: pass with a flag</option><option value="Critical">Critical: stop the row</option></select></div>
      {draft.severity === "Critical" && <div><label htmlFor="rule-onCritical">Send critical rows to</label>
        <select id="rule-onCritical" value={draft.onCritical} onChange={event => set("onCritical", event.target.value as Draft["onCritical"])}><option>Quarantine</option><option>Reject</option></select></div>}
      <div><label htmlFor="rule-focus">Who needs to see it?</label>
        <select id="rule-focus" value={draft.focus} onChange={event => set("focus", event.target.value as Draft["focus"])}><option value="General">Everyone</option><option value="Finance">Finance view</option><option value="Operations">Operations view</option></select></div></div>
    {text("description", "Why does this rule exist? (optional, shown with its findings)", { maxLength: 500 })}
    <p className="rule-preview" aria-live="polite"><strong>In words:</strong> {check ? describeCheck(check) : "Fill in the fields to see the rule as a sentence."}</p>
    <div className="actions"><button className="button" type="submit" disabled={busy}>{busy ? "Saving…" : mode === "propose" ? "Send proposal" : "Save rule"}</button><button className="button secondary" type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}
