import type { Metadata } from "next";
export const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(/\/$/, "");
export const navigation = [["/how-it-works/", "How it works"], ["/packages/", "Packages"], ["/who-its-for/", "Who it is for"], ["/ai-agents/", "AI agents"], ["/demo/", "Try the demo"], ["/contact/", "Book a demo"]] as const;
export const packages = [
  { id: "audit", name: "Data & Process Audit", duration: "1–2 weeks", lead: "Know where to start.", description: "Find the data and process failures that create rework, delays and avoidable cost.", items: ["Data-quality assessment", "Process findings and ownership gaps", "Prioritised action plan"] },
  { id: "fix", name: "Fix & Automate", duration: "2–6 weeks", lead: "Resolve the recurring problems.", description: "Turn the findings into practical fixes and checks that fit the way your team works.", items: ["Agreed data and process fixes", "Automated validation and routing", "Handover documentation"] },
  { id: "continuous", name: "Continuous Quality", duration: "Ongoing · monthly review", lead: "Keep the improvement working.", description: "Make quality visible over time and give your team a clear response when something changes.", items: ["Quality monitoring and alerts", "Regular quality reporting", "Monthly review and improvement priorities"] },
] as const;
export const agentPackages = [
  { id: "agent-readiness", name: "Agent Data Readiness Check", lead: "Before an agent touches it.", description: "Find out whether the data an agent will read is complete, valid and consistent enough to act on.", items: ["Review of the sources the agent reads", "Missing, conflicting and ambiguous fields", "Readiness findings with priorities"] },
  { id: "agent-guardrails", name: "Fix and Guardrails", lead: "Decide what may pass.", description: "Fix the causes and set explicit rules for what goes through, what is flagged and what waits for a person.", items: ["Agreed data fixes", "Validation rules with severities", "Quarantine and human-review routes"] },
  { id: "agent-monitoring", name: "Agent Data Monitoring", lead: "Notice when inputs change.", description: "Keep checking the data the agent reads, so a changed source or a new pattern of errors is seen early.", items: ["Recurring input-quality checks", "Exception trends and reporting", "Scheduled review of the rules"] },
] as const;
export function pageMetadata(title: string, description: string, path: string): Metadata {
  const fullTitle = `${title} | HOPn DataTrust`;
  return { title: fullTitle, description, alternates: { canonical: path }, openGraph: { title: fullTitle, description, url: path, siteName: "HOPn DataTrust", type: "website" } };
}
