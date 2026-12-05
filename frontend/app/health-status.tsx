"use client";

import { useEffect, useState } from "react";

export default function HealthStatus() {
  const [status, setStatus] = useState("Checking API connection…");
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    const base = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
    fetch(`${base}/health`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Unavailable");
        const result = await response.json();
        if (result.status !== "ok") throw new Error("Unexpected response");
        if (active) setStatus("API connected · Ready for the next build step");
      })
      .catch(() => {
        if (!active) return;
        if (!controller.signal.aborted) setStatus("API unavailable. Start the backend and reload this page.");
        else setStatus("API connection timed out. Start the backend and reload this page.");
      })
      .finally(() => clearTimeout(timer));
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, []);
  return <p role="status" className="status">{status}</p>;
}
