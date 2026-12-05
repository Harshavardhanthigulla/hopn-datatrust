"use client";
import { useEffect, useRef, useState } from "react";
import { apiUrl, waitForApi } from "../../lib/api";
import type { QualityResult, Route } from "../../lib/quality-types";

const MAX_BYTES = 5 * 1024 * 1024;
const routeClass = (route: Route) => `badge ${route.toLowerCase().replaceAll(" ", "-")}`;

function download(content: string, name: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = name; document.body.appendChild(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function Demo() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<QualityResult | null>(null);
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
    void waitForApi(controller.signal).then(() => { if (active) { setReady(true); if (!running.current) setMessage("Ready to check your CSV."); } })
      .catch(() => { if (active && !running.current) setMessage("The service is slow to start. Choose a file or the sample to retry."); })
      .finally(() => { clearTimeout(timer); clearTimeout(waking); });
    return () => { active = false; clearTimeout(timer); clearTimeout(waking); controller.abort(); running.current?.abort(); };
  }, []);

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
        const sample = await fetch(`${apiUrl}/api/sample.csv`, { signal: controller.signal });
        if (!sample.ok) throw new Error("The sample could not be loaded. Please try again.");
        body = await sample.blob();
      }
      setMessage("Checking completeness, duplicates, validity and consistency…");
      const response = await fetch(`${apiUrl}/api/check`, { method: "POST", headers: { "Content-Type": "text/csv" }, body, cache: "no-store", signal: controller.signal });
      const payload = await response.json().catch(() => { throw new Error("The service returned an unexpected response. Please try again."); });
      if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "The file could not be analysed. Please try again.");
      if (typeof payload.score !== "number" || !payload.routing?.rows || !payload.cleaned) throw new Error("The service returned incomplete results. Please try again.");
      setResult(payload as QualityResult); setSource(useSample ? "Synthetic sample" : file!.name);
      setMessage(`Analysis complete. ${payload.file.rows} rows checked. Score ${payload.score} out of 100.`);
      setTimeout(() => resultsHeading.current?.focus(), 0);
    } catch (caught) {
      if (controller.signal.aborted) setError("The request was cancelled or timed out. Please try again with a smaller file or wait for the service to restart.");
      else setError(caught instanceof TypeError ? "Could not reach the service. Check your connection and try again." : caught instanceof Error ? caught.message : "Unable to analyse the file.");
      setMessage(""); setReady(false);
    } finally { clearTimeout(timer); running.current = null; setBusy(false); }
  }

  return <div className="demo">
    <section className="upload-panel" aria-labelledby="upload-title"><div><p className="eyebrow">Start with a CSV</p><h2 id="upload-title">Find the issues. Understand the reasons.</h2><p>Use synthetic data only. Up to 5 MB, UTF-8, with a header row. Uploads are processed in memory and are not retained by the server.</p><p className="small">Results stay in this page until you clear them, leave or reload. No account needed.</p></div>
      <div><label htmlFor="csv-file">Choose your CSV</label><input id="csv-file" type="file" accept=".csv,text/csv" disabled={busy} aria-describedby="file-help" onChange={(event) => { setFile(event.target.files?.[0] || null); setError(""); }} /><p id="file-help" className="small">Maximum 5 MB (5,242,880 bytes). The sample includes deliberately planted issues.</p><div className="actions"><button className="button" disabled={busy} onClick={() => void analyse(false)}>Check my CSV</button><button className="button secondary" disabled={busy} onClick={() => void analyse(true)}>Use sample file</button></div></div>
    </section>
    <div className="status-line"><p role="status" aria-live="polite">{message}</p>{busy && <button className="text-button" onClick={() => running.current?.abort()}>Cancel request</button>}</div>
    {error && <p className="error-message" role="alert">{error}</p>}
    <noscript><p>This demo needs JavaScript to upload a CSV and display results.</p></noscript>
    {result && <section className="results" aria-labelledby="results-title">
      <div className="section-heading"><div><p className="eyebrow">Your scorecard</p><h2 id="results-title" ref={resultsHeading} tabIndex={-1}>{source}</h2><p>{result.file.rows.toLocaleString()} rows · {result.file.columns} columns · Original input assessed</p></div><button className="text-button" onClick={() => { setResult(null); setMessage("Results cleared. Ready for another CSV."); }}>Clear results</button></div>
      <div className="score-overview"><div className="score-block"><span className="score">{result.score.toFixed(1)}</span><span>out of 100</span><p>Quality score</p></div><div><h3>Every deduction is visible.</h3><p>The score uses illustrative, deliberately strict thresholds. It measures these checks, not business correctness or regulatory compliance.</p><p className="small">100 minus {result.deductions.reduce((sum, d) => sum + d.points, 0).toFixed(1)} points in deductions = {result.score.toFixed(1)}.</p></div></div>
      <div className="metric-grid">{result.deductions.map(d => <article key={d.code}><h3>{({ MISSING_VALUES: "Missing values", INVALID_VALUES: "Invalid values", INCONSISTENT_VALUES: "Inconsistent values" } as Record<string, string>)[d.code] || d.check}</h3><strong>{d.assessed ? `${(d.rate * 100).toFixed(1)}%` : "Not assessed"}</strong><p>{d.assessed ? `${d.count.toLocaleString()} / ${d.denominator.toLocaleString()} eligible ${d.code === "MISSING_VALUES" ? "cells" : d.code.includes("DUPLICATES") ? "rows" : "values"} affected` : "No eligible values"}</p><p className="deduction">−{d.points.toFixed(1)} points <span>/ {d.max_points} maximum</span></p><code>{d.code}</code></article>)}</div>
      <details className="explanation"><summary>How the checks and scoring work</summary><p>Each deduction is min(cap, cap × affected rate ÷ threshold), rounded to one decimal. Caps and thresholds: missing cells 30 points at 10%; exact duplicates 20 at 5%; invalid values 30 at 5%; inconsistent values 15 at 10%; suspected duplicates 5 at 5%.</p><p>Missing values include blanks, whitespace, null and N/A. Validity checks non-empty values in inferred email, date and number columns. Consistency checks whitespace and case variants in eligible categorical columns.</p><p>Fuzzy column: <strong>{result.fuzzy.column || "None"}</strong> — {result.fuzzy.column_reason}. Similarity threshold: {result.fuzzy.threshold * 100}%. Names are normalised, sorted and compared with the next five neighbours. Empty rows, exact duplicates and values outside 4–60 normalised characters are excluded. This can miss matches; similar names are not proof of duplicate people.</p><p>Dates: ISO YYYY-MM-DD, DD.MM.YYYY and DD Mon YYYY. Slash dates convert only when there is one distinct valid calendar reading; otherwise they are flagged as ambiguous or invalid.</p></details>
      <section className="result-section"><h2>Completeness &amp; detected types</h2><div className="table-scroll" tabIndex={0} role="region" aria-label="Column completeness"><table><thead><tr><th scope="col">Column</th><th scope="col">Completeness</th><th scope="col">Type &amp; reasoning</th><th scope="col">Consistency</th></tr></thead><tbody>{result.columns.map(c => <tr key={c.name}><th scope="row">{c.name}</th><td><div className="completeness"><meter min="0" max="100" value={c.completeness} aria-label={`${c.name} completeness`} /><span>{c.completeness}%</span></div><span className="small">{c.missing} missing / {result.file.rows} rows</span></td><td><strong>{c.type}</strong><br /><span className="small">{c.type_reason}</span></td><td>{c.consistency_checked ? "Checked" : "Not assessed"}</td></tr>)}</tbody></table></div></section>
      <section className="result-section"><h2>Top issues</h2><p>Ranked by severity × rows affected. Up to 10 issues, with up to 3 example rows each.</p>{result.top_issues.length === 0 ? <p className="notice">No issues were found by the assessed checks.</p> : result.top_issues.map(issue => <details className="issue" key={`${issue.code}-${issue.column}`}><summary><span><strong>{issue.code}</strong>{issue.column && ` · ${issue.column}`}<span className="small"> {issue.rows_affected} rows affected</span></span><span className={routeClass(issue.route)}>{issue.route}</span></summary><p>{issue.explanation}</p>{issue.examples.map(example => <div className="example" key={example.row}><h3>Row {example.row}</h3><p>{example.detail}</p><dl>{Object.entries(example.values).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value || "(empty)"}</dd></div>)}</dl></div>)}</details>)}</section>
      <section className="result-section"><h2>Row routing</h2><div className="routing-summary">{Object.entries(result.routing.summary).map(([route, count]) => <div key={route}><span className={routeClass(route as Route)}>{route}</span><strong>{count.toLocaleString()}</strong></div>)}</div><p className="small">The most severe issue decides the route. Pass: no detected issues. Flag: missing or inconsistent values, or ambiguous dates. Quarantine: invalid values or suspected duplicates. Reject: empty records or extra exact copies.</p><div className="table-scroll" tabIndex={0} role="region" aria-label="Row routing results"><table><caption>First {Math.min(100, result.file.rows)} of {result.file.rows.toLocaleString()} rows. The JSON report includes every row’s route and reasons.</caption><thead><tr><th scope="col">Row</th><th scope="col">Route</th><th scope="col">Reasons</th></tr></thead><tbody>{result.routing.rows.slice(0, 100).map(row => <tr key={row.row}><th scope="row">{row.row}</th><td><span className={routeClass(row.route)}>{row.route}</span></td><td>{row.reasons.length ? <ul className="reasons">{row.reasons.map((reason, i) => <li key={i}><code>{reason.code}</code>{reason.column && ` (${reason.column})`}: {reason.detail}</li>)}</ul> : "No issues detected"}</td></tr>)}</tbody></table></div></section>
      <section className="download-panel"><h2>Take the findings with you.</h2><p>The cleaned CSV contains {result.cleaned.rows_kept.toLocaleString()} Pass / Pass with flag rows; {result.cleaned.rows_excluded.toLocaleString()} rows are excluded. It trims whitespace, normalises eligible category casing and converts unambiguous dates.</p><p className="small">The JSON includes all routes and reasons, plus selected examples. It does not contain every original row value. Keep your original file.</p><div className="actions"><button className="button" onClick={() => download(result.cleaned.csv, "hopn-cleaned.csv", "text/csv;charset=utf-8")}>Download cleaned CSV</button><button className="button secondary" onClick={() => { const { cleaned, ...report } = result; download(JSON.stringify({ ...report, cleaned: { rows_kept: cleaned.rows_kept, rows_excluded: cleaned.rows_excluded } }, null, 2), "hopn-issues.json", "application/json"); }}>Download issues JSON</button></div></section>
    </section>}
  </div>;
}
