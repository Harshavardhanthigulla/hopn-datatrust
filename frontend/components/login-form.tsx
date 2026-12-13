"use client";
import { useState } from "react";
import type { FormEvent } from "react";
import { readable, signIn, waitForApi } from "../lib/api";
import { sessionEnded } from "../lib/session";

// Demo credentials, published on purpose: the accounts hold synthetic data only.
const accounts = [
  { username: "admin", role: "Admin", can: "Creates, edits and activates rules. Approves proposals." },
  { username: "analyst", role: "Analyst", can: "Runs checks and proposes rules. Finance view." },
  { username: "viewer", role: "Viewer", can: "Sees results only. Operations view." },
];

export default function LoginForm({ onSignedIn }: { onSignedIn?: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function submit(name: string, secret: string) {
    if (busy) return;
    if (!name.trim() || !secret) { setError("Enter a username and password, or choose a demo account."); return; }
    setBusy(true); setError(""); setMessage("Signing in…");
    const waking = setTimeout(() => setMessage("Waking up the server… The first connection can take about a minute."), 4000);
    try {
      await waitForApi(AbortSignal.timeout(90000));
      await signIn(name, secret);
      onSignedIn?.();
    } catch (caught) { setError(readable(caught)); setMessage(""); setBusy(false); }
    finally { clearTimeout(waking); }
  }

  return <section className="login-panel" aria-labelledby="login-title">
    <div>
      <h2 id="login-title">Sign in to the demo</h2>
      {sessionEnded() && <p className="notice" role="status">Your session has ended. Please sign in again.</p>}
      <form onSubmit={(event: FormEvent) => { event.preventDefault(); void submit(username, password); }}>
        <label htmlFor="login-username">Username</label>
        <input id="login-username" autoComplete="username" autoCapitalize="none" maxLength={64} value={username} onChange={event => setUsername(event.target.value)} />
        <label htmlFor="login-password">Password</label>
        <input id="login-password" type="password" autoComplete="current-password" maxLength={256} value={password} onChange={event => setPassword(event.target.value)} />
        <button className="button" type="submit" disabled={busy}>Sign in</button>
      </form>
      <p role="status" aria-live="polite" className="small">{message}</p>
      {error && <p className="error-message" role="alert">{error}</p>}
      <noscript><p>The demo needs JavaScript.</p></noscript>
    </div>
    <div>
      <h3>Or try a role</h3>
      <p className="small">Three test accounts with synthetic data. One click signs you in.</p>
      <ul className="account-list">{accounts.map(account => <li key={account.username}>
        <div><strong>{account.role}</strong><p className="small">{account.can}</p><p className="small"><code>{account.username}</code> / <code>{account.username}-demo</code></p></div>
        <button className="button secondary" type="button" disabled={busy} onClick={() => void submit(account.username, `${account.username}-demo`)}>Sign in as {account.role}</button>
      </li>)}</ul>
    </div>
  </section>;
}
