"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { apiJson, readable, waitForApi } from "../../lib/api";
import { inviteToken } from "../../lib/invite";
import { can, saveSession } from "../../lib/session";
import type { User } from "../../lib/session";

type Invited = { email: string; name: string; role: string; department: string };
const MIN_PASSWORD = 12;

export default function Invite() {
  const router = useRouter();
  const token = useRef<string | null | undefined>(undefined);
  const [invited, setInvited] = useState<Invited | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (token.current === undefined) {
      token.current = inviteToken(window.location.hash);
      // Take the token out of the address bar and the history.
      window.history.replaceState(null, "", window.location.pathname);
    }
    const value = token.current;
    if (!value) { setError("This page needs the full invite link. Open the link your administrator sent you."); return; }
    let cancelled = false;
    (async () => {
      try {
        await waitForApi(AbortSignal.timeout(90000));
        const found = await apiJson<Invited>("/api/invite/check", "POST", { token: value });
        if (!cancelled) { setInvited(found); setName(found.name); }
      } catch (caught) { if (!cancelled) setError(readable(caught)); }
    })();
    return () => { cancelled = true; };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!name.trim()) { setError("Enter your name."); return; }
    if (password.length < MIN_PASSWORD) { setError(`The password needs at least ${MIN_PASSWORD} characters.`); return; }
    if (password !== repeat) { setError("The two passwords are not the same."); return; }
    setBusy(true); setError("");
    try {
      const signedIn = await apiJson<{ access_token: string; user: User }>("/api/invite/accept", "POST", { token: token.current, name: name.trim(), password });
      saveSession({ token: signedIn.access_token, user: signedIn.user });
      router.push(can(signedIn.user, "run_checks") ? "/demo/" : "/results/");
    } catch (caught) { setError(readable(caught)); setBusy(false); }
  }

  if (!invited) return error
    ? <section className="login-panel single"><div><p className="error-message" role="alert">{error}</p><Link href="/login/">Go to sign in</Link></div></section>
    : <p className="workspace-loading" role="status">Checking your invitation…</p>;

  return <section className="login-panel single" aria-labelledby="invite-title"><div>
    <h2 id="invite-title">You are joining as {invited.role}</h2>
    <p>{invited.email} · {invited.department === "All" ? "All findings" : `${invited.department} view`}</p>
    <form onSubmit={submit} noValidate>
      <label htmlFor="invite-name">Your name</label>
      <input id="invite-name" autoComplete="name" maxLength={80} value={name} onChange={event => setName(event.target.value)} />
      <input type="email" autoComplete="username" value={invited.email} readOnly hidden />
      <label htmlFor="invite-password">New password (at least {MIN_PASSWORD} characters)</label>
      <input id="invite-password" type="password" autoComplete="new-password" maxLength={256} value={password} onChange={event => setPassword(event.target.value)} />
      <label htmlFor="invite-repeat">Repeat the password</label>
      <input id="invite-repeat" type="password" autoComplete="new-password" maxLength={256} value={repeat} onChange={event => setRepeat(event.target.value)} />
      <button className="button" type="submit" disabled={busy}>Create my account</button>
    </form>
    {error && <p className="error-message" role="alert">{error}</p>}
  </div></section>;
}
