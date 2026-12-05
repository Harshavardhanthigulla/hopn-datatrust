import Link from "next/link";
export function PageIntro({ eyebrow, title, children }: { eyebrow: string; title: string; children: React.ReactNode }) {
  return <section className="page-intro"><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><div className="intro">{children}</div></section>;
}
export function ContactCta() {
  return <section className="cta-band"><div><p className="eyebrow">A practical place to start</p><h2>Bring us the problem.<br />We’ll help define the next step.</h2></div><Link className="button light" href="/contact/">Book a demo</Link></section>;
}
