"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import LoginForm from "../../components/login-form";
import { signOut } from "../../lib/api";
import { can, getSession, useSession } from "../../lib/session";

export default function Login() {
  const router = useRouter();
  const session = useSession();
  if (session === undefined) return <p className="workspace-loading" role="status">Loading…</p>;
  if (session) return <section className="login-panel single"><div><h2>You are signed in as {session.user.name}.</h2><div className="actions">
    <Link className="button" href={can(session.user, "run_checks") ? "/demo/" : "/results/"}>Continue</Link>
    <button className="button secondary" onClick={() => signOut()}>Sign out</button></div></div></section>;
  return <LoginForm onSignedIn={() => { const user = getSession()?.user; router.push(user && can(user, "run_checks") ? "/demo/" : "/results/"); }} />;
}
