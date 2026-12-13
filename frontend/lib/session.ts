"use client";
import { useSyncExternalStore } from "react";

export type Permission = "view_results" | "run_checks" | "propose_rules" | "manage_rules" | "manage_users";
// Roles are rows in the database, so a role is any name; what it may do is in `permissions`.
export type User = { id: number; email: string; name: string; role: string; focus: "All" | "Finance" | "Operations"; organisation: string; permissions: Permission[] };
export type Session = { token: string; user: User };

// sessionStorage: the token disappears with the tab. The server checks every request,
// so the stored user only decides which buttons are shown.
const KEY = "hopn-session-v2"; // v2: users have an email, so older stored sessions are ignored
const CHANGED = "hopn-session-changed";
let cachedRaw: string | null = null;
let cached: Session | null = null;
let ended = false;

export function getSession(): Session | null {
  let raw: string | null = null;
  try { raw = sessionStorage.getItem(KEY); } catch { /* storage blocked: treat as signed out */ }
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    try { cached = raw ? JSON.parse(raw) as Session : null; } catch { cached = null; }
  }
  return cached;
}

export function saveSession(session: Session) {
  ended = false;
  sessionStorage.setItem(KEY, JSON.stringify(session));
  window.dispatchEvent(new Event(CHANGED));
}

/** `expired` is true when the server refused the token, so the sign-in form can say why it appeared. */
export function clearSession(expired = false) {
  ended = expired;
  sessionStorage.removeItem(KEY);
  window.dispatchEvent(new Event(CHANGED));
}

export const sessionEnded = () => ended;

function subscribe(listener: () => void) {
  window.addEventListener(CHANGED, listener);
  return () => window.removeEventListener(CHANGED, listener);
}

/** undefined while the static HTML is loading, null when signed out. */
export function useSession(): Session | null | undefined {
  return useSyncExternalStore<Session | null | undefined>(subscribe, getSession, () => undefined);
}

export const can = (user: User, permission: Permission) => user.permissions.includes(permission);
