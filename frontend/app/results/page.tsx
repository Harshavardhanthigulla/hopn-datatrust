import { Suspense } from "react";
import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Results from "./results";
export const metadata = { ...pageMetadata("Results", "Saved data-quality checks from the last 7 days, shown for your role.", "/results/"), robots: { index: false } };
// Suspense: the open run is in the address (?run=12), which is only known in the browser.
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Saved checks" title="Every check, for seven days."><p>The same score for everyone, with the findings that matter to your role.</p></PageIntro><Suspense fallback={<p className="workspace-loading" role="status">Loading…</p>}><Results /></Suspense></main>; }
