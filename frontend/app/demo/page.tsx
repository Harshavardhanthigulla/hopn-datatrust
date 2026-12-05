import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Demo from "./demo";
export const metadata = pageMetadata("Data Quality Check", "Upload a CSV or try synthetic sample data. See quality scores, explained deductions, row routing and cleaned downloads.", "/demo/");
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Live data quality demo" title="See what your data is telling you."><p>One CSV. Clear checks. A reason behind every deduction.</p></PageIntro><Demo /></main>; }
