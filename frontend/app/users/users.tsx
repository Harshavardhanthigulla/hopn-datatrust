"use client";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import Workspace from "../../components/workspace";
import { apiJson, readable } from "../../lib/api";
import { inviteLink } from "../../lib/invite";
import { can } from "../../lib/session";
import type { User } from "../../lib/session";

type Person = { id: number; email: string; name: string; role: string; department: string; status: "active" | "invited" | "deactivated"; is_bootstrap: boolean };
type Role = { name: string; description: string; permissions: string[] };
type Invitation = { user: Person; invite_token: string };
const departments = ["All", "Finance", "Operations"];
const statusLabel = { active: "Active", invited: "Invited", deactivated: "Deactivated" };

export default function Users() {
  return <Workspace>{user => can(user, "manage_users") ? <UserManager me={user} /> : <p className="notice">Your role ({user.role}) cannot manage users.</p>}</Workspace>;
}

function UserManager({ me }: { me: User }) {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [roles, setRoles] = useState<Role[]>([]);
  const [link, setLink] = useState<{ email: string; url: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("Viewer");
  const [department, setDepartment] = useState("All");

  async function load() { setPeople((await apiJson<{ users: Person[] }>("/api/users")).users); }
  useEffect(() => {
    Promise.all([load(), apiJson<{ roles: Role[] }>("/api/roles").then(found => setRoles(found.roles))])
      .catch(caught => setError(readable(caught)));
  }, []);

  async function act(change: () => Promise<unknown>, done: string): Promise<boolean> {
    if (busy) return false;
    setBusy(true); setError(""); setMessage("");
    try { await change(); await load(); setMessage(done); return true; }
    catch (caught) { setError(readable(caught)); await load().catch(() => {}); return false; }
    finally { setBusy(false); }
  }

  const show = (made: Invitation) => { setCopied(false); setLink({ email: made.user.email, url: inviteLink(window.location.origin, made.invite_token) }); };

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!email.trim() || !name.trim()) { setError("Enter the person's email and name."); return; }
    setLink(null);
    const made = await act(async () => show(await apiJson<Invitation>("/api/users", "POST", { email: email.trim(), name: name.trim(), role, department })), `Created ${email.trim()}.`);
    if (made) { setEmail(""); setName(""); }
  }

  async function copy() {
    if (!link) return;
    try { await navigator.clipboard.writeText(link.url); setCopied(true); }
    catch { setError("Could not copy. Select the link and copy it yourself."); }
  }

  function newLink(person: Person) {
    if (person.status === "active" && !window.confirm(`Give ${person.email} a new link? Their current password stops working.`)) return;
    setLink(null);
    void act(async () => show(await apiJson<Invitation>(`/api/users/${person.id}/invite`, "POST")), `New link for ${person.email}.`);
  }

  if (!people) return error ? <p className="error-message" role="alert">{error}</p> : <p className="workspace-loading" role="status">Loading the users…</p>;
  const change = (person: Person, body: object, done: string) => void act(() => apiJson(`/api/users/${person.id}`, "PATCH", body), done);

  return <div className="demo">
    <p role="status" aria-live="polite" className={message ? "success-message" : ""}>{message}</p>
    {error && <p className="error-message" role="alert">{error}</p>}
    {link && <section className="invite-link" aria-labelledby="link-title">
      <h2 id="link-title">Invite link for {link.email}</h2>
      <p>Shown only now. Send it to this person yourself; anyone who has it can set the password. It works once, for 48 hours.</p>
      <label htmlFor="invite-url">Link</label>
      <input id="invite-url" readOnly value={link.url} onFocus={event => event.target.select()} />
      <div className="row-actions"><button className="button small-button" onClick={() => void copy()}>{copied ? "Copied" : "Copy link"}</button><button className="text-button" onClick={() => setLink(null)}>Close</button></div>
    </section>}

    <form className="rule-form" onSubmit={create} noValidate aria-labelledby="create-title">
      <h2 id="create-title">Create a user</h2>
      <div className="form-two">
        <div><label htmlFor="user-email">Email</label><input id="user-email" type="email" autoComplete="off" maxLength={254} value={email} onChange={event => setEmail(event.target.value)} /></div>
        <div><label htmlFor="user-name">Name</label><input id="user-name" autoComplete="off" maxLength={80} value={name} onChange={event => setName(event.target.value)} /></div>
        <div><label htmlFor="user-role">Role</label><select id="user-role" value={role} onChange={event => setRole(event.target.value)}>{roles.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}</select><p className="small">{roles.find(item => item.name === role)?.description}</p></div>
        <div><label htmlFor="user-department">Department view</label><select id="user-department" value={department} onChange={event => setDepartment(event.target.value)}>{departments.map(item => <option key={item}>{item}</option>)}</select></div>
      </div>
      <button className="button" type="submit" disabled={busy}>Create user and get link</button>
    </form>

    <h2>Users</h2>
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Users"><table>
      <thead><tr><th scope="col">Person</th><th scope="col">Role</th><th scope="col">View</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
      <tbody>{people.map(person => {
        const locked = person.id === me.id || person.is_bootstrap;
        return <tr key={person.id}>
          <th scope="row">{person.name}<br /><span className="small">{person.email}</span></th>
          <td>{locked ? person.role : <select aria-label={`Role of ${person.email}`} value={person.role} disabled={busy} onChange={event => change(person, { role: event.target.value }, `${person.email} is now ${event.target.value}.`)}>{roles.map(item => <option key={item.name}>{item.name}</option>)}</select>}</td>
          <td>{locked ? person.department : <select aria-label={`Department view of ${person.email}`} value={person.department} disabled={busy} onChange={event => change(person, { department: event.target.value }, `${person.email} now has the ${event.target.value} view.`)}>{departments.map(item => <option key={item}>{item}</option>)}</select>}</td>
          <td><span className={`badge ${person.status === "active" ? "pass" : "off"}`}>{statusLabel[person.status]}</span></td>
          <td>{locked ? <span className="small">{person.is_bootstrap ? "Set by the server" : "Your account"}</span> : <div className="row-actions">
            {person.status !== "deactivated" && <button className="text-button" disabled={busy} onClick={() => newLink(person)}>New link<span className="visually-hidden"> for {person.email}</span></button>}
            <button className={`text-button${person.status === "deactivated" ? "" : " danger"}`} disabled={busy} onClick={() => { if (person.status === "deactivated") change(person, { active: true }, `${person.email} is reactivated.`); else if (window.confirm(`Deactivate ${person.email}? They are signed out at once.`)) change(person, { active: false }, `${person.email} is deactivated.`); }}>{person.status === "deactivated" ? "Reactivate" : "Deactivate"}<span className="visually-hidden"> {person.email}</span></button>
          </div>}</td>
        </tr>;
      })}</tbody>
    </table></div>
  </div>;
}
