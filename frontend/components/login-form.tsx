"use client";
import Link from "next/link";
import { useState } from "react";
import type { FormEvent } from "react";
import { readable, signIn, waitForApi } from "../lib/api";
import { sessionEnded } from "../lib/session";

export default function LoginForm({ onSignedIn }: { onSignedIn?: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!email.trim() || !password) { setError("Enter your email and password."); return; }
    setBusy(true); setError(""); setMessage("Signing in…");
    const waking = setTimeout(() => setMessage("Waking up the server… The first connection can take about a minute."), 4000);
    try {
      await waitForApi(AbortSignal.timeout(90000));
      await signIn(email.trim(), password);
      onSignedIn?.();
    } catch (caught) { setError(readable(caught)); setMessage(""); setBusy(false); }
    finally { clearTimeout(waking); }
  }

  return <section className="login-panel" aria-labelledby="login-title">
    <div>
      <h2 id="login-title">Sign in to the demo</h2>
      {sessionEnded() && <p className="notice" role="status">Your session has ended. Please sign in again.</p>}
      <form onSubmit={submit} noValidate>
        <label htmlFor="login-email">Email</label>
        <input id="login-email" type="email" autoComplete="username" autoCapitalize="none" maxLength={254} value={email} onChange={event => setEmail(event.target.value)} />
        <label htmlFor="login-password">Password</label>
        <input id="login-password" type="password" autoComplete="current-password" maxLength={256} value={password} onChange={event => setPassword(event.target.value)} />
        <button className="button" type="submit" disabled={busy}>Sign in</button>
      </form>
      <p role="status" aria-live="polite" className="small">{message}</p>
      {error && <p className="error-message" role="alert">{error}</p>}
      <noscript><p>The demo needs JavaScript.</p></noscript>
    </div>
    <div>
      <h3>Access is by invitation</h3>
      <p>An administrator creates your account and sends you a one-time link, where you choose your own password.</p>
      <p className="small">No account yet? <Link href="/contact/">Ask for demo access</Link>.</p>
      <ul className="check-list">
        <li><strong>Admin</strong> manages users and rules, and approves proposals.</li>
        <li><strong>Analyst</strong> runs checks and proposes rules.</li>
        <li><strong>Viewer</strong> sees results only.</li>
      </ul>
    </div>
  </section>;
}
