"use client";
import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { waitForApi } from "../lib/api";
export default function ApiWarmup() {
  const pathname = usePathname();
  useEffect(() => {
    // The demo owns its visible check; other pages warm quietly on navigation.
    if (pathname.replace(/\/$/, "") === "/demo") return;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 90000);
    void waitForApi(controller.signal).catch(() => {}).finally(() => clearTimeout(timer));
    return () => { clearTimeout(timer); controller.abort(); };
  }, [pathname]);
  return null;
}
