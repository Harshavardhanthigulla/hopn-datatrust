import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Rules from "./rules";
export const metadata = { ...pageMetadata("Rules", "Domain packs and organisation rules: see, propose, approve and edit data-quality rules without code.", "/rules/"), robots: { index: false } };
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Rule layers" title="Your rules, in plain words."><p>Domain packs for your type of data, and organisation rules you define yourself. No code.</p></PageIntro><Rules /></main>; }
