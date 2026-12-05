import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "HOPn DataTrust | Find, fix, keep fixed",
  description: "Find where poor data and broken processes cost your organisation money. Fix the causes and keep quality under control.",
  openGraph: {
    title: "HOPn DataTrust",
    description: "Find the problem. Fix the cause. Keep quality under control.",
    type: "website",
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <header><a className="brand" href="/">HOPn <span>DataTrust</span></a><span>Data quality. Business clarity.</span></header>
    {children}
    <footer>HOPn DataTrust · Local development preview</footer>
  </body></html>;
}
