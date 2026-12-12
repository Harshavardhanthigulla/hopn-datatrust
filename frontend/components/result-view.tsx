"use client";
import { useState } from "react";
import { download } from "../lib/download";
import { issuesReport, routingRows } from "../lib/report";
import type { Finding, Layer, QualityResult, Route } from "../lib/quality-types";
import { LayerBadge, RouteBadge, SeverityBadge } from "./badges";
import Scorecard from "./scorecard";

const rowCount = (n: number) => `${n.toLocaleString()} ${n === 1 ? "row" : "rows"}`;

function FindingItem({ finding }: { finding: Finding }) {
  return <details className="issue">
    <summary><span><strong>{finding.rule_name}</strong>{finding.column && ` · ${finding.column}`}
      <span className="small">{rowCount(finding.rows_affected)} affected{finding.rule_set && ` · ${finding.rule_set}`}</span></span>
      <span className="badges"><LayerBadge layer={finding.layer} /><SeverityBadge severity={finding.severity} /><RouteBadge route={finding.route} /></span></summary>
    <p>{finding.explanation}</p>
    {finding.examples.map(example => <div className="example" key={example.row}><h3>Row {example.row}</h3><p>{example.detail}</p>
      <dl>{Object.entries(example.values).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value || "(empty)"}</dd></div>)}</dl></div>)}
    <p className="small">Rule code: <code>{finding.code}</code></p>
  </details>;
}

function Findings({ result }: { result: QualityResult }) {
  const [layer, setLayer] = useState<Layer | "All">("All");
  const layers = (["Base", "Domain", "Organisation"] as const).filter(name => result.findings.some(f => f.layer === name));
  const shown = result.findings.filter(f => layer === "All" || f.layer === layer);
  return <section className="result-section"><h2>Findings</h2>
    <p>Ranked by route and rows affected, with up to 3 example rows each.{result.findings_total > result.findings.length && ` Showing the first ${result.findings.length} of ${result.findings_total}.`}</p>
    {layers.length > 1 && <div className="filter" role="group" aria-label="Filter findings by layer">{(["All", ...layers] as const).map(name =>
      <button key={name} aria-pressed={layer === name} onClick={() => setLayer(name)}>{name} ({name === "All" ? result.findings.length : result.findings.filter(f => f.layer === name).length})</button>)}</div>}
    {shown.length === 0 ? <p className="notice">{result.view.hidden_findings ? "No findings in your view." : "No issues were found by the assessed checks."}</p>
      : shown.map(finding => <FindingItem key={`${finding.code}-${finding.column}`} finding={finding} />)}
  </section>;
}

function RulesApplied({ result }: { result: QualityResult }) {
  if (!result.rule_results.length) return null;
  const label = { passed: "Passed", failed: "Failed", not_assessed: "Not assessed" };
  return <section className="result-section"><h2>Rules applied</h2><p>The active rules of the chosen rule sets, including the ones that passed.{result.view.hidden_rules > 0 && ` ${result.view.hidden_rules} more ${result.view.hidden_rules === 1 ? "rule was" : "rules were"} applied outside your view.`}</p>
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Rules applied"><table><thead><tr><th scope="col">Rule</th><th scope="col">Layer</th><th scope="col">Severity</th><th scope="col">Result</th></tr></thead>
      <tbody>{result.rule_results.map(rule => <tr key={rule.code}><th scope="row">{rule.rule_name}<br /><span className="small">{rule.rule_set}</span></th><td><LayerBadge layer={rule.layer} /></td><td><SeverityBadge severity={rule.severity} /></td>
        <td><strong>{label[rule.status]}</strong><br /><span className="small">{rule.status === "not_assessed" ? rule.not_assessed_reason : `${rowCount(rule.rows_affected)} affected, ${rule.values_checked.toLocaleString()} values checked`}</span></td></tr>)}</tbody></table></div></section>;
}

/** One result, used for a check that just ran and for a saved run. */
export default function ResultView({ result }: { result: QualityResult }) {
  const { view, routing, cleaned } = result;
  const csv = cleaned.csv;
  const partial = routing.rows_stored !== undefined && routing.rows_stored < (routing.rows_with_issues ?? 0);
  return <>
    {result.file.ignored_columns?.length > 0 && <p className="notice">This looks like a cleaned download. Its {result.file.ignored_columns.join(" and ")} columns were ignored, and row numbers below refer to the file you just uploaded. Rows that were flagged before can still be flagged.</p>}
    {view.hidden_findings > 0 && <p className="notice">You see General and {view.focus} findings. {view.hidden_findings} more {view.hidden_findings === 1 ? "finding is" : "findings are"} outside your view. The score, the routes and the deductions count every rule, so they are the same for everyone.</p>}
    <Scorecard result={result} />
    <details className="explanation"><summary>How the checks and scoring work</summary><p>Base: each deduction is min(cap, cap × affected rate ÷ threshold), rounded to one decimal. Caps and thresholds: missing cells 30 points at 10%; exact duplicates 20 at 5%; invalid values 30 at 5%; inconsistent values 15 at 10%; suspected duplicates 5 at 5%.</p><p>Domain and Organisation rules: one separate deduction each, up to 15 points, reached when 5% of the checked values fail. A Critical failure counts fully, a Warning counts half and Info costs nothing.</p><p>Missing values include blanks, whitespace, null and N/A. Validity checks non-empty values in inferred email, date and number columns. Consistency checks whitespace and case variants in eligible categorical columns.</p><p>Fuzzy column: <strong>{result.fuzzy.column || "None"}</strong> — {result.fuzzy.column_reason}. Similarity threshold: {result.fuzzy.threshold * 100}%. Names are normalised, sorted and compared with the next five neighbours. Empty rows, exact duplicates and values outside 4–60 normalised characters are excluded. This can miss matches, especially typos near the start of a name. Similar names are not proof of duplicate people, so they receive a warning rather than automatic quarantine.</p><p>Dates: ISO YYYY-MM-DD, DD.MM.YYYY and DD Mon YYYY. Slash dates convert only when there is one distinct valid calendar reading; otherwise they are flagged as ambiguous or invalid.</p></details>
    <Findings result={result} />
    <RulesApplied result={result} />
    <section className="result-section"><h2>Completeness &amp; detected types</h2><div className="table-scroll column-table" tabIndex={0} role="region" aria-label="Column completeness"><table><thead><tr><th scope="col">Column</th><th scope="col">Completeness</th><th scope="col">Type &amp; reasoning</th><th scope="col">Consistency</th></tr></thead><tbody>{result.columns.map(c => <tr key={c.name}><th scope="row">{c.name}</th><td><div className="completeness"><meter min="0" max="100" value={c.completeness} aria-label={`${c.name} completeness`} /><span>{c.completeness}%</span></div><span className="small">{c.missing} missing / {result.file.rows} rows</span></td><td><strong>{c.type}</strong><br /><span className="small">{c.type_reason}</span></td><td>{c.consistency_checked ? "Checked" : "Not assessed"}</td></tr>)}</tbody></table></div></section>
    <section className="result-section"><h2>Row routing</h2><div className="routing-summary">{Object.entries(routing.summary).map(([route, count]) => <div key={route}><RouteBadge route={route as Route} /><strong>{count.toLocaleString()}</strong></div>)}</div>
      <p className="small">The most severe finding decides the route. Critical findings send a row to Quarantine or Reject, Warnings let it pass with a flag, and Info is only reported.</p>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Row routing results"><table><caption>First {Math.min(100, result.file.rows)} of {result.file.rows.toLocaleString()} rows.{!partial && " The JSON report includes every row’s route and reasons."}</caption><thead><tr><th scope="col">Row</th><th scope="col">Route</th><th scope="col">Reasons</th></tr></thead><tbody>{routingRows(result, 100).map(row => <tr key={row.row}><th scope="row">{row.row}</th><td><RouteBadge route={row.route} /></td><td>
        {row.reasons.length > 0 && <ul className="reasons">{row.reasons.map((reason, i) => <li key={i}><strong>{result.finding_codes[reason.code]?.rule_name ?? reason.code}</strong>{reason.column && ` (${reason.column})`}: {result.reason_codes[reason.code]}{reason.matches_row && ` Related row: ${reason.matches_row}.`}</li>)}</ul>}
        {row.hidden_reasons ? <span className="small">{row.hidden_reasons} {row.hidden_reasons === 1 ? "reason" : "reasons"} outside your view</span> : row.reasons.length === 0 && "No issues detected"}</td></tr>)}</tbody></table></div></section>
    <section className="download-panel"><h2>Take the findings with you.</h2>
      {csv !== undefined ? <><p>The cleaned CSV contains {cleaned.rows_kept.toLocaleString()} Pass / Pass with flag rows; {cleaned.rows_excluded.toLocaleString()} rows are excluded. It trims whitespace, normalises eligible category casing and converts unambiguous dates.</p><p className="small">The CSV preserves the input separator, includes a UTF-8 BOM, and prefixes formula-like text with an apostrophe for spreadsheet safety. Valid signed numbers are preserved. The JSON includes all routes and reasons in your view, plus selected examples. It does not contain every original row value. Keep your original file.</p></>
        : <p>The cleaned file is not stored, so it could only be downloaded right after the check.{partial && ` This saved report holds the first ${routing.rows_stored} of ${routing.rows_with_issues?.toLocaleString()} rows with issues.`}</p>}
      <div className="actions">{csv !== undefined && <button className="button" onClick={() => download(csv, "hopn-cleaned.csv", "text/csv;charset=utf-8")}>Download cleaned CSV</button>}<button className="button secondary" onClick={() => download(JSON.stringify(issuesReport(result), null, 2), "hopn-issues.json", "application/json")}>Download issues JSON</button></div></section>
  </>;
}
