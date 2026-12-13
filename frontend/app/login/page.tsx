import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Login from "./login";
export const metadata = { ...pageMetadata("Sign in", "Sign in to the HOPn DataTrust demo as Admin, Analyst or Viewer.", "/login/"), robots: { index: false } };
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Demo access" title="Choose a role. See what changes."><p>The same data-quality checks, with different permissions for each role.</p></PageIntro><Login /></main>; }
