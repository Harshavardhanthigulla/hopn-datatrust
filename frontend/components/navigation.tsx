"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { navigation } from "../lib/site";
export default function Navigation() {
  const [open, setOpen] = useState(false);
  const pathname = usePathname().replace(/\/$/, "");
  return <header className="site-header"><div className="header-inner">
    <Link href="/" className="brand" aria-label="HOPn DataTrust home">HOPn<span className="brand-divider" /><span>DataTrust</span></Link>
    <button className="menu-toggle" aria-expanded={open} aria-controls="main-navigation" onClick={() => setOpen(!open)}>Menu {open ? "−" : "+"}</button>
    <nav id="main-navigation" aria-label="Main navigation" className={open ? "nav open" : "nav"} onKeyDown={(event) => { if (event.key === "Escape") { setOpen(false); document.querySelector<HTMLButtonElement>(".menu-toggle")?.focus(); } }}>
      {navigation.map(([href, label]) => <Link key={href} href={href} aria-current={pathname === href.replace(/\/$/, "") ? "page" : undefined} onClick={() => setOpen(false)} className={href === "/contact/" ? "nav-cta" : undefined}>{label}</Link>)}
    </nav>
  </div></header>;
}
