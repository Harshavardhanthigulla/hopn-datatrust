"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { can, useSession } from "../lib/session";
import type { User } from "../lib/session";
import LoginForm from "./login-form";

const tabs = [["/demo/", "Check data"], ["/results/", "Results"], ["/rules/", "Rules"]] as const;
const usersTab = ["/users/", "Users"] as const;

/** Shows the sign-in form until someone is signed in, then the page with its tabs and the current role. */
export default function Workspace({ children }: { children: (user: User) => React.ReactNode }) {
  const session = useSession();
  const pathname = usePathname().replace(/\/$/, "");
  if (session === undefined) return <p className="workspace-loading" role="status">Loading…</p>;
  if (session === null) return <LoginForm />;
  const { user } = session;
  return <>
    <div className="workspace-bar">
      <nav aria-label="Demo workspace">{(can(user, "manage_users") ? [...tabs, usersTab] : tabs).map(([href, label]) => <Link key={href} href={href} aria-current={pathname === href.replace(/\/$/, "") ? "page" : undefined}>{label}</Link>)}</nav>
      <p>{user.name} · <strong>{user.role}</strong> · {user.focus === "All" ? "All findings" : `${user.focus} view`}</p>
    </div>
    {/* A new key per account, so nothing one role loaded stays on screen for the next. */}
    <div key={user.email}>{children(user)}</div>
  </>;
}
