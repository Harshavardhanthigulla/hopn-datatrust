import { apiUrl } from "./config";
import { errorMessage } from "./errors";
import { clearSession, getSession, saveSession } from "./session";
import type { User } from "./session";

/** An answer from the API that is not a success; `message` can be shown to the user as it is. */
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

/** One text for every failure, so no raw browser error reaches the page. */
export function readable(caught: unknown): string {
  if (caught instanceof ApiError) return caught.message;
  if (caught instanceof DOMException && (caught.name === "TimeoutError" || caught.name === "AbortError")) return "The request was cancelled or timed out. Please try again.";
  if (caught instanceof TypeError) return "Could not reach the service. Check your connection and try again.";
  return caught instanceof Error ? caught.message : "Something went wrong. Please try again.";
}

/** Call the API as the signed-in user. A 401 ends the session, which brings the sign-in form back. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = getSession()?.token;
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${apiUrl}${path}`, { cache: "no-store", signal: AbortSignal.timeout(30000), ...init, headers });
  if (response.ok) return response;
  const body = await response.json().catch(() => ({}));
  // Only end the session this request was made with, not one started while it was on its way.
  if (response.status === 401 && token && getSession()?.token === token) clearSession(true);
  throw new ApiError(errorMessage(body.detail, "The service could not complete this. Please try again."), response.status);
}

export async function apiJson<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await apiFetch(path, body === undefined ? { method }
    : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return response.json() as Promise<T>;
}

export async function signIn(email: string, password: string): Promise<void> {
  const response = await fetch(`${apiUrl}/api/login`, {
    method: "POST", headers: { "Content-Type": "application/json" }, cache: "no-store",
    body: JSON.stringify({ email, password }), signal: AbortSignal.timeout(30000),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(errorMessage(body.detail, "Sign-in is not available right now. Please try again."), response.status);
  saveSession({ token: body.access_token as string, user: body.user as User });
}

/** End the session on the server too, so a copied token stops working; sign out locally either way. */
export function signOut(): void {
  // apiFetch reads the token before its first await, so clearing right after is safe.
  void apiFetch("/api/logout", { method: "POST", keepalive: true }).catch(() => {});
  clearSession();
}

// Poll readiness before uploading so cold starts do not consume the upload timeout.
export async function waitForApi(signal: AbortSignal): Promise<void> {
  while (!signal.aborted) {
    try {
      const response = await fetch(`${apiUrl}/health`, { cache: "no-store", signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]) });
      if (response.ok && (await response.json()).status === "ok") return;
    } catch { if (signal.aborted) break; }
    await new Promise<void>((resolve) => {
      const done = () => { clearTimeout(timer); signal.removeEventListener("abort", done); resolve(); };
      const timer = setTimeout(done, 2000);
      signal.addEventListener("abort", done, { once: true });
    });
  }
  throw new Error("The service is taking longer than expected. Please try again in a moment.");
}
