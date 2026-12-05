export const apiUrl = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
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
