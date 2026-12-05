import type { Metadata } from "next";
import Link from "next/link";
import Navigation from "../components/navigation";
import ApiWarmup from "./health-status";
import { navigation, siteUrl } from "../lib/site";
import "./globals.css";
export const metadata: Metadata = {
  metadataBase: new URL(siteUrl), title: "HOPn DataTrust",
  description: "Find where poor data and broken processes cost money. Fix the causes and keep quality under control.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <Navigation /><ApiWarmup />{children}
    <footer className="site-footer"><div><Link className="brand" href="/">HOPn <span>DataTrust</span></Link><p>Better data. Clearer decisions.</p></div>
      <nav aria-label="Footer navigation">{navigation.map(([href, label]) => <Link key={href} href={href}>{label}</Link>)}</nav>
      <p className="footer-note">HOPn DataTrust &middot; Demonstration website. Use synthetic data in the quality check.</p>
    </footer>
  </body></html>;
}
