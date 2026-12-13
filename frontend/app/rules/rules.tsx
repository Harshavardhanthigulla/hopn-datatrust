"use client";
import { useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { LayerBadge, SeverityBadge } from "../../components/badges";
import Workspace from "../../components/workspace";
import { ApiError, apiJson, readable } from "../../lib/api";
import { download } from "../../lib/download";
import { describeCheck, makeId } from "../../lib/rules";
import type { Rule, RuleSet, Severity } from "../../lib/rules";
import { can } from "../../lib/session";
import type { User } from "../../lib/session";
import RuleForm from "./rule-form";
import type { FormMode } from "./rule-form";

const MAX_IMPORT_BYTES = 1024 * 1024;
const statusLabel = { proposed: "Waiting for approval", active: "Active", inactive: "Off", rejected: "Rejected" };
const activeCount = (set: RuleSet) => set.rules.filter(rule => rule.status === "active").length;
/** Run one change on the server; resolves to whether it worked. */
type Act = (change: () => Promise<unknown>, done: string) => Promise<boolean>;

export default function Rules() { return <Workspace>{user => <RuleManager user={user} />}</Workspace>; }

function RuleManager({ user }: { user: User }) {
  const manage = can(user, "manage_rules");
  const propose = can(user, "propose_rules");
  const [sets, setSets] = useState<RuleSet[] | null>(null);
  const [selected, setSelected] = useState("organisation");
  const [form, setForm] = useState<{ mode: FormMode; rule?: Rule } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const alert = useRef<HTMLParagraphElement>(null);

  async function load() { setSets((await apiJson<{ rule_sets: RuleSet[] }>("/api/rule-sets")).rule_sets); }
  useEffect(() => { load().catch(caught => setError(readable(caught))); }, []);

  const act: Act = async (change, done) => {
    if (busy) return false;
    setBusy(true); setError(""); setMessage("");
    try { await change(); await load(); setMessage(done); return true; }
    catch (caught) {
      setError(readable(caught));
      // Someone else may have changed the rules meanwhile: show the current state next to the reason.
      if (caught instanceof ApiError && (caught.status === 409 || caught.status === 404)) await load().catch(() => {});
      requestAnimationFrame(() => alert.current?.scrollIntoView({ block: "center" }));
      return false;
    } finally { setBusy(false); }
  };

  if (!sets) return error ? <p className="error-message" role="alert">{error}</p> : <p className="workspace-loading" role="status">Loading the rules…</p>;
  const current = sets.find(set => set.id === selected) ?? sets[0];
  if (!current) return <p className="error-message" role="alert">No rule sets are available.</p>;
  const url = `/api/rule-sets/${current.id}`;
  const waiting = sets.map(set => ({ set, count: set.rules.filter(rule => rule.status === "proposed").length })).filter(entry => entry.count > 0);
  const open = (id: string) => { setSelected(id); setForm(null); setError(""); setMessage(""); };
  const startForm = (mode: FormMode, rule?: Rule) => { setForm({ mode, rule }); setError(""); setMessage(""); };

  return <div className="demo">
    {!manage && <p className="notice">{propose ? "As an Analyst you can propose rules. They apply only after an Admin approves them." : "As a Viewer you can read and export the rules, but not change them."}</p>}
    {waiting.length > 0 && <p className="notice">Waiting for approval: {waiting.map(({ set, count }, i) => <span key={set.id}>{i > 0 && ", "}<button className="text-button inline" onClick={() => open(set.id)}>{set.name} ({count})</button></span>)}</p>}
    <div className="rules-layout">
      <div>
        <nav aria-label="Rule sets" className="set-list">{(["Domain", "Organisation"] as const).map(layer => <div key={layer}><h2>{layer === "Domain" ? "Domain packs" : "Organisation rules"}</h2>
          {sets.filter(set => set.layer === layer).map(set => <button key={set.id} aria-current={set.id === current.id ? "true" : undefined} onClick={() => open(set.id)}>{set.name}<span className="small">{set.active ? `${activeCount(set)} active ${activeCount(set) === 1 ? "rule" : "rules"}` : "Switched off"}</span></button>)}</div>)}</nav>
        {manage && <AdminTools sets={sets} busy={busy} act={act} open={id => { setSelected(id); setForm(null); }} fail={text => { setMessage(""); setError(text); }} />}
      </div>
      <section aria-labelledby="set-title" className="set-detail">
        <div className="section-heading">
          <div><h2 id="set-title">{current.name}</h2><p className="badges"><LayerBadge layer={current.layer} /><span className={`badge ${current.active ? "pass" : "off"}`}>{current.active ? "Active" : "Switched off"}</span></p></div>
          <div className="row-actions">
            <button className="text-button" disabled={busy} onClick={() => void act(async () => download(JSON.stringify(await apiJson(`${url}/export`), null, 2), `hopn-rules-${current.id}.json`, "application/json"), `Exported ${current.name}.`)}>Export JSON</button>
            {manage && <button className="text-button" disabled={busy} onClick={() => void act(() => apiJson(`${url}/${current.active ? "deactivate" : "activate"}`, "POST"), `${current.name} is now ${current.active ? "switched off" : "active"}.`)}>{current.active ? "Switch off" : "Activate"}</button>}</div>
        </div>
        <p>{current.description}</p>
        {current.updated_at && current.updated_by && current.updated_by !== "system" && <p className="small">Last changed by {current.updated_by} on {new Date(current.updated_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</p>}
        <p role="status" aria-live="polite" className={message ? "success-message" : ""}>{message}</p>
        {error && <p className="error-message" role="alert" ref={alert}>{error}</p>}
        {form ? <RuleForm key={`${current.id}-${form.rule?.id ?? form.mode}`} mode={form.mode} rule={form.rule} takenIds={current.rules.map(rule => rule.id)} onCancel={() => setForm(null)} onSave={async rule => {
          const saved = form.mode === "edit" ? await act(() => apiJson(`${url}/rules/${rule.id}`, "PUT", rule), `Saved “${rule.name}”.`)
            : form.mode === "add" ? await act(() => apiJson(`${url}/rules`, "POST", rule), `Added “${rule.name}”. It applies from the next check.`)
              : await act(() => apiJson(`${url}/proposals`, "POST", rule), `Sent “${rule.name}” to the Admin for approval.`);
          if (saved) setForm(null);
        }} /> : propose && <div className="actions"><button className="button" onClick={() => startForm(manage ? "add" : "propose")}>{manage ? "Add a rule" : "Propose a rule"}</button></div>}
        {current.rules.length === 0 ? <p className="notice">No rules yet. {propose ? "Define the first one without code." : "An Admin or Analyst can define them without code."}</p>
          : <ul className="rule-list">{current.rules.map(rule => <RuleItem key={rule.id} rule={rule} url={url} manage={manage} busy={busy} act={act} edit={() => startForm("edit", rule)} closeForm={() => setForm(null)} />)}</ul>}
      </section>
    </div>
  </div>;
}

function RuleItem({ rule, url, manage, busy, act, edit, closeForm }: { rule: Rule; url: string; manage: boolean; busy: boolean; act: Act; edit: () => void; closeForm: () => void }) {
  const ruleUrl = `${url}/rules/${rule.id}`;
  // Repeats the rule name for screen readers, so "Edit" is never ambiguous in a list of buttons.
  const named = (text: string) => <>{text}<span className="visually-hidden"> {rule.name}</span></>;
  return <li className={rule.status}>
    <div><h3>{rule.name}</h3><p>{describeCheck(rule.check)}</p>{rule.description && <p className="small">{rule.description}</p>}
      <p className="small">{rule.focus === "General" ? "Everyone" : `${rule.focus} view`}{rule.severity === "Critical" && ` · Critical rows go to ${rule.on_critical}`}{rule.proposed_by && ` · Proposed by ${rule.proposed_by}`}{rule.approved_by && ` · Approved by ${rule.approved_by}`}</p></div>
    <div className="rule-side"><p className="badges"><SeverityBadge severity={rule.severity} /><span className={`badge status-${rule.status}`}>{statusLabel[rule.status]}</span></p>
      {manage && <>
        {rule.status === "proposed" && <div className="row-actions">
          <button className="button small-button" disabled={busy} onClick={() => void act(() => apiJson(`${ruleUrl}/approve`, "POST"), `Approved “${rule.name}”. It applies from the next check.`)}>{named("Approve")}</button>
          <button className="button secondary small-button" disabled={busy} onClick={() => void act(() => apiJson(`${ruleUrl}/reject`, "POST"), `Rejected “${rule.name}”.`)}>{named("Reject")}</button></div>}
        <label className="visually-hidden" htmlFor={`severity-${rule.id}`}>Severity of {rule.name}</label>
        <select id={`severity-${rule.id}`} value={rule.severity} disabled={busy} onChange={event => { const severity = event.target.value as Severity; void act(() => apiJson(ruleUrl, "PATCH", { severity }), `“${rule.name}” is now ${severity}.`); }}><option>Info</option><option>Warning</option><option>Critical</option></select>
        <div className="row-actions">
          {(rule.status === "active" || rule.status === "inactive") && <button className="text-button" disabled={busy} onClick={() => void act(() => apiJson(ruleUrl, "PATCH", { status: rule.status === "active" ? "inactive" : "active" }), `“${rule.name}” is now ${rule.status === "active" ? "off" : "active"}.`)}>{named(rule.status === "active" ? "Switch off" : "Switch on")}</button>}
          <button className="text-button" disabled={busy} onClick={edit}>{named("Edit")}</button>
          <button className="text-button danger" disabled={busy} onClick={() => { if (window.confirm(`Delete the rule “${rule.name}”?`)) { closeForm(); void act(() => apiJson(ruleUrl, "DELETE"), `Deleted “${rule.name}”.`); } }}>{named("Delete")}</button></div></>}</div>
  </li>;
}

/** New rule set, JSON import and the reset that puts the shared demo back. */
function AdminTools({ sets, busy, act, open, fail }: { sets: RuleSet[]; busy: boolean; act: Act; open: (id: string) => void; fail: (text: string) => void }) {
  const [name, setName] = useState<string | null>(null);

  async function create(event: FormEvent) {
    event.preventDefault();
    const title = name?.trim();
    if (!title) return;
    const id = makeId(title, sets.map(set => set.id));
    if (await act(() => apiJson("/api/rule-sets", "POST", { id, name: title, layer: "Organisation" }), `Created ${title}.`)) { setName(null); open(id); }
  }

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const text = file.size > MAX_IMPORT_BYTES ? null : await file.text();
    event.target.value = ""; // so choosing the same file again works
    if (text === null) { fail("The file is larger than 1 MB. A rule set should be much smaller."); return; }
    let body: unknown;
    try { body = JSON.parse(text); } catch { fail("This file is not valid JSON. Use a file exported from this page."); return; }
    const id = typeof body === "object" && body !== null && "id" in body ? String(body.id) : "";
    const existing = sets.find(set => set.id === id);
    if (existing && !window.confirm(`“${existing.name}” already exists. Replace it, including its proposals, with the imported file?`)) return;
    if (await act(() => apiJson(`/api/rule-sets/import${existing ? "?replace=true" : ""}`, "POST", body), `Imported ${file.name}.`)) open(id);
  }

  async function reset() {
    if (!window.confirm("Reset all rules to the original demo? This removes every other rule set, all proposals and all changes. Saved results stay.")) return;
    if (await act(() => apiJson("/api/rule-sets/reset", "POST"), "All rules are back to the original demo.")) open("organisation");
  }

  return <div className="set-tools"><h2>Manage</h2>
    {name === null ? <button className="text-button" onClick={() => setName("")}>New organisation rule set</button>
      : <form onSubmit={create}><label htmlFor="new-set">Name of the rule set</label><input id="new-set" autoFocus maxLength={120} value={name} onChange={event => setName(event.target.value)} />
        <div className="row-actions"><button className="text-button" type="submit" disabled={busy || !name.trim()}>Create</button><button className="text-button" type="button" onClick={() => setName(null)}>Cancel</button></div></form>}
    <label htmlFor="import-file">Import rules (JSON)</label><input id="import-file" type="file" accept=".json,application/json" disabled={busy} onChange={event => void importFile(event)} />
    <button className="text-button danger" disabled={busy} onClick={() => void reset()}>Reset all rules to the demo default</button></div>;
}
