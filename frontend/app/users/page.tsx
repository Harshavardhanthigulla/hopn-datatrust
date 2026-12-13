import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Users from "./users";
export const metadata = { ...pageMetadata("Users", "Create and manage users of the HOPn DataTrust demo.", "/users/"), robots: { index: false } };
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Access" title="Who can do what."><p>Invite people, choose their role and end their access.</p></PageIntro><Users /></main>; }
