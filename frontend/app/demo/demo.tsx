"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import ResultView from "../../components/result-view";
import Workspace from "../../components/workspace";
import { apiFetch, apiJson, readable, waitForApi } from "../../lib/api";
import type { QualityResult, Run } from "../../lib/quality-types";
import type { RuleSet } from "../../lib/rules";
import { can } from "../../lib/session";

const MAX_BYTES = 5 * 1024 * 1024;
const SAMPLES = ["supplier", "patient", "finance", "product"]; // packs with their own synthetic sample file
const activeRules = (set: RuleSet) => set.rules.filter(rule => rule.status === "active").length;
type CheckResult = QualityResult & { run: ({ saved: true } & Pick<Run, "id" | "kept_until">) | { saved: false; message: string } };

export default function Demo() {
  return <Workspace>{user => can(user, "run_checks") ? <Checker /> : <section className="notice"><h2>Your role sees results only</h2>
    <p>You can open every saved check, in your own view. Running a check needs a role that may run checks, such as Analyst or Admin.</p><div className="actions"><Link className="button" href="/results/">See the results</Link></div></section>}</Workspace>;
}

function Checker() {
  const [sets, setSets] = useState<RuleSet[] | null>(null);
  const [pack, setPack] = useState("");
  const [organisation, setOrganisation] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<CheckResult | null>(null);
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("Checking demo availability…");
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = useRef<AbortController | null>(null);
  const resultsHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 90000);
    const waking = setTimeout(() => { if (active && !running.current) setMessage("Waking up the server… The first connection can take about a minute."); }, 3000);
    void (async () => {
      try {
        await waitForApi(controller.signal);
        if (!active) return;
        setReady(true);
        const { rule_sets } = await apiJson<{ rule_sets: RuleSet[] }>("/api/rule-sets");
        if (!active) return;
        setSets(rule_sets.filter(set => set.active));
        // Organisation rules are meant for every file, so they start selected once there are any.
        setOrganisation(rule_sets.filter(set => set.active && set.layer === "Organisation" && activeRules(set) > 0).map(set => set.id).slice(0, 4));
        if (!running.current) setMessage("Ready to check your CSV.");
      } catch (caught) {
        if (active && !running.current) setMessage(controller.signal.aborted ? "The service is slow to start. Choose a file or the sample to retry." : `Rule sets could not be loaded. ${readable(caught)} Base checks still work.`);
      } finally { clearTimeout(timer); clearTimeout(waking); }
    })();
    return () => { active = false; clearTimeout(timer); clearTimeout(waking); controller.abort(); running.current?.abort(); };
  }, []);

  // Focus after React has rendered the results, so keyboard and screen-reader users land on them.
  useEffect(() => { if (result) resultsHeading.current?.focus(); }, [result]);

  const packs = sets?.filter(set => set.layer === "Domain") ?? [];
  const organisationSets = sets?.filter(set => set.layer === "Organisation") ?? [];
  const packName = packs.find(set => set.id === pack)?.name;
  const hasSample = SAMPLES.includes(pack);

  async function analyse(useSample: boolean) {
    if (running.current) return;
    setError("");
    if (!useSample && !file) { setError("Choose a CSV file first, or use the sample."); return; }
    if (!useSample && file && (!file.name.toLowerCase().endsWith(".csv") || file.size === 0 || file.size > MAX_BYTES)) {
      setError(file.size > MAX_BYTES ? "The file is larger than 5 MB. Please choose a smaller CSV." : file.size === 0 ? "The file is empty. Choose a CSV with a header and data rows." : "Choose a file with a .csv extension."); return;
    }
    const controller = new AbortController();
    running.current = controller; setBusy(true); setResult(null);
    let timer = setTimeout(() => controller.abort(), 90000);
    try {
      if (!ready) { setMessage("Waking up the server… Your file has not been uploaded yet."); await waitForApi(controller.signal); setReady(true); }
      clearTimeout(timer); timer = setTimeout(() => controller.abort(), 120000);
      let body: Blob = file!;
      if (useSample) {
        setMessage("Loading the synthetic sample…");
        body = await (await apiFetch(hasSample ? `/api/samples/${pack}.csv` : "/api/sample.csv", { signal: controller.signal })).blob();
      }
      const chosen = [pack, ...organisation].filter(Boolean);
      setMessage(chosen.length ? "Running the Base checks and your rule sets…" : "Running the Base checks…");
      const response = await apiFetch(`/api/check?rule_sets=${encodeURIComponent(chosen.join(","))}`, { method: "POST", headers: { "Content-Type": "text/csv" }, body, signal: controller.signal });
      const payload = await response.json().catch(() => null) as CheckResult | null;
      if (typeof payload?.score !== "number" || !payload.routing?.rows || !payload.findings || !payload.view || !payload.cleaned || !payload.run) throw new Error("The service returned incomplete results. Please try again.");
      setResult(payload); setSource(useSample ? `Synthetic sample${hasSample && packName ? `: ${packName}` : ""}` : file!.name);
      setMessage(`Analysis complete. ${payload.file.rows} rows checked. Score ${payload.score} out of 100.`);
    } catch (caught) {
      setError(controller.signal.aborted ? "The request was cancelled or timed out. Please try again with a smaller file or wait for the service to restart." : readable(caught));
      setMessage(""); if (caught instanceof TypeError) setReady(false);
    } finally { clearTimeout(timer); running.current = null; setBusy(false); }
  }

  return <div className="demo">
    <section className="upload-panel" aria-labelledby="upload-title">
      <div><p className="eyebrow">1. Choose the rules</p><h2 id="upload-title">Which rules should apply?</h2>
        <p>The Base checks always run. Add a domain pack for your type of data, and your organisation’s own rules.</p>
        <label htmlFor="pack" className="spaced">Domain pack</label>
        <select id="pack" value={pack} disabled={busy || !sets} onChange={event => setPack(event.target.value)}><option value="">None (Base checks only)</option>{packs.map(set => <option key={set.id} value={set.id}>{set.name} ({activeRules(set)} rules)</option>)}</select>
        {organisationSets.length > 0 && <fieldset disabled={busy}><legend>Organisation rules</legend>{organisationSets.map(set => <label className="check" key={set.id}>
          <input type="checkbox" checked={organisation.includes(set.id)} disabled={activeRules(set) === 0 || (!organisation.includes(set.id) && organisation.length >= 4)} onChange={event => setOrganisation(event.target.checked ? [...organisation, set.id] : organisation.filter(id => id !== set.id))} />
          {set.name} <span>({activeRules(set) === 0 ? "no active rules yet" : `${activeRules(set)} active`})</span></label>)}</fieldset>}
        <p className="small"><Link href="/rules/">See or change the rules</Link></p></div>
      <div><p className="eyebrow">2. Choose the data</p><label htmlFor="csv-file">Choose your CSV</label><input id="csv-file" type="file" accept=".csv,text/csv" disabled={busy} aria-describedby="file-help" onChange={(event) => { setFile(event.target.files?.[0] || null); setError(""); }} />
        <p id="file-help" className="small">Synthetic data only. UTF-8 with a header row, up to 5 MB, 100,000 rows, 200 columns and 1 million cells.</p>
        <div className="actions"><button className="button" disabled={busy} onClick={() => void analyse(false)}>Check my CSV</button><button className="button secondary" disabled={busy} onClick={() => void analyse(true)}>{hasSample ? "Use this pack’s sample" : "Use sample file"}</button></div>
        <p className="small"><strong>What is kept:</strong> your file is not stored. The result, with up to 3 example rows per finding, is saved for 7 days, and every user of this demo organisation can open it.</p></div>
    </section>
    <div className="status-line"><p role="status" aria-live="polite">{message}</p>{busy && <button className="text-button" onClick={() => running.current?.abort()}>Cancel request</button>}</div>
    {error && <p className="error-message" role="alert">{error}</p>}
    {result && <section className="results" aria-labelledby="results-title">
      <div className="section-heading"><div><p className="eyebrow">Your scorecard</p><h2 id="results-title" ref={resultsHeading} tabIndex={-1}>{source}</h2>
        <p>{result.file.rows.toLocaleString()} rows · {result.file.columns} columns · {result.rule_sets.length ? `Base + ${result.rule_sets.map(set => set.name).join(" + ")}` : "Base checks only"}</p>
        <p className="small">{result.run.saved ? <>Saved as <Link href={`/results/?run=${result.run.id}`}>run {result.run.id}</Link> until {new Date(result.run.kept_until).toLocaleDateString("en-GB", { day: "numeric", month: "long" })}.</> : result.run.message}</p></div>
        <button className="text-button" onClick={() => { setResult(null); setMessage("Results cleared. Ready for another CSV."); }}>Clear results</button></div>
      <ResultView result={result} />
    </section>}
  </div>;
}
