import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Demo from "./demo";
export const metadata = pageMetadata("Data Quality Check", "Check a CSV against Base checks, domain packs and your organisation's own rules. See explained scores, findings by layer and row routing.", "/demo/");
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Live data quality demo" title="See what your data is telling you."><p>One CSV. Three layers of rules. A reason behind every deduction.</p></PageIntro><Demo /></main>; }
