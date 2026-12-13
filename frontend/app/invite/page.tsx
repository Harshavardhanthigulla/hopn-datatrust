import { PageIntro } from "../../components/page-parts";
import { pageMetadata } from "../../lib/site";
import Invite from "./invite";
export const metadata = { ...pageMetadata("Set your password", "Accept your invitation to the HOPn DataTrust demo.", "/invite/"), robots: { index: false } };
export default function Page() { return <main id="main" className="container"><PageIntro eyebrow="Invitation" title="Choose your password."><p>Only you will know it. Your administrator cannot see it.</p></PageIntro><Invite /></main>; }
