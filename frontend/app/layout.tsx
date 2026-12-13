import type { Metadata } from "next";
import Link from "next/link";
import Navigation from "../components/navigation";
import ApiWarmup from "./health-status";
import { apiOrigin } from "../lib/config";
import { navigation, siteUrl } from "../lib/site";
import "./globals.css";
export const metadata: Metadata = {
  metadataBase: new URL(siteUrl), title: "HOPn DataTrust",
  description: "Find where poor data and broken processes cost money. Fix the causes and keep quality under control.",
};
// Limits what the page may load and where it may send data, so an injected script could not
// pass the sign-in token to another site. A static export has no per-request nonce, hence
// 'unsafe-inline' for Next's own inline scripts. `next dev` needs eval, so production only.
const policy = `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ${apiOrigin} https://formspree.io; object-src 'none'; base-uri 'self'; form-action 'self'`;
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" data-scroll-behavior="smooth">{process.env.NODE_ENV === "production" && <head><meta httpEquiv="Content-Security-Policy" content={policy} /></head>}<body>
    <a className="skip-link" href="#main">Skip to content</a>
    <Navigation /><ApiWarmup />{children}
    <footer className="site-footer"><div><Link className="brand" href="/">HOPn <span>DataTrust</span></Link><p>Better data. Clearer decisions.</p></div>
      <nav aria-label="Footer navigation">{navigation.map(([href, label]) => <Link key={href} href={href}>{label}</Link>)}</nav>
      <p className="footer-note">HOPn DataTrust &middot; Demonstration website. Use synthetic data in the quality check.</p>
    </footer>
  </body></html>;
}
