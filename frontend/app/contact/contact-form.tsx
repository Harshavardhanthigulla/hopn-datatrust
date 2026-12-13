"use client";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { agentPackages, packages } from "../../lib/site";

export default function ContactForm() {
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState("");
  const formId = process.env.NEXT_PUBLIC_FORMSPREE_ID?.trim();
  useEffect(() => { const value = new URLSearchParams(window.location.search).get("package"); if ([...packages, ...agentPackages].some(p => p.id === value)) setSelected(value!); }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (busy) return;
    setError(""); setSuccess(false);
    const form = event.currentTarget;
    const data = new FormData(form);
    for (const name of ["name", "email", "message"]) {
      if (!String(data.get(name) || "").trim()) { setError(`Please enter your ${name}.`); form.querySelector<HTMLInputElement>(`[name="${name}"]`)?.focus(); return; }
    }
    if (!formId) { setError("Enquiries are not available yet. Please return once the contact form is connected."); return; }
    setBusy(true);
    try {
      const response = await fetch(`https://formspree.io/f/${encodeURIComponent(formId)}`, { method: "POST", body: data, headers: { Accept: "application/json" }, signal: AbortSignal.timeout(30000) });
      if (!response.ok) throw new Error(response.status === 429 ? "Too many requests. Please wait a moment before trying again." : "Your enquiry could not be sent. Please try again later.");
      setSuccess(true); form.reset(); setSelected("");
    } catch (caught) { setError(caught instanceof Error && caught.name === "TimeoutError" ? "The request timed out. Delivery is uncertain; please wait before trying again." : caught instanceof TypeError ? "Could not connect. Check your connection and try again." : caught instanceof Error ? caught.message : "Unable to send your enquiry."); }
    finally { setBusy(false); }
  }

  return <form className="contact-form" onSubmit={submit}>
    {!formId && <p className="notice">This preview is not accepting enquiries yet. You can explore the form, but no message will be sent.</p>}
    <div className="form-two"><div><label htmlFor="contact-name">Name <span>(required)</span></label><input id="contact-name" name="name" autoComplete="name" maxLength={120} required /></div><div><label htmlFor="contact-email">Email <span>(required)</span></label><input id="contact-email" name="email" type="email" autoComplete="email" maxLength={254} required /></div></div>
    <label htmlFor="contact-company">Organisation <span>(optional)</span></label><input id="contact-company" name="company" autoComplete="organization" maxLength={200} />
    <label htmlFor="contact-package">I’m interested in</label><select id="contact-package" name="package" value={selected} onChange={event => setSelected(event.target.value)}><option value="">A demo / help choosing</option><optgroup label="Data quality">{packages.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</optgroup><optgroup label="AI agents">{agentPackages.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</optgroup></select>
    <label htmlFor="contact-message">What would you like to improve? <span>(required)</span></label><textarea id="contact-message" name="message" rows={6} minLength={10} maxLength={5000} required aria-describedby="message-help" /><p id="message-help" className="small">10–5,000 characters. Please share the challenge, not the underlying records.</p>
    <div className="honeypot" aria-hidden="true"><label htmlFor="contact-gotcha">Leave this empty</label><input id="contact-gotcha" name="_gotcha" tabIndex={-1} autoComplete="off" /></div>
    <button className="button" type="submit" disabled={busy}>{busy ? "Sending…" : "Send enquiry"}</button>
    <p className="small">By sending, you ask us to respond to your enquiry using the details above.</p>
    {error && <p className="error-message" role="alert">{error}</p>}<div role="status" aria-live="polite">{success && <p className="success-message">Thank you. Your enquiry has been sent. We’ll reply to the email address you entered; no automatic confirmation email is sent.</p>}</div>
  </form>;
}
