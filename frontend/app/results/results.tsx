"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import ResultView from "../../components/result-view";
import Workspace from "../../components/workspace";
import { apiJson, readable } from "../../lib/api";
import type { QualityResult, Run } from "../../lib/quality-types";
import type { RuleSet } from "../../lib/rules";
import { can } from "../../lib/session";

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function Results() {
  const run = useSearchParams().get("run");
  return <Workspace>{user => run && /^\d{1,9}$/.test(run) ? <OneRun id={run} key={run} /> : <RunList mayCheck={can(user, "run_checks")} />}</Workspace>;
}

function RunList({ mayCheck }: { mayCheck: boolean }) {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    apiJson<{ runs: Run[] }>("/api/runs").then(body => { if (active) setRuns(body.runs); }).catch(caught => { if (active) setError(readable(caught)); });
    // Names are a nicety: without them the list shows the rule set ids.
    apiJson<{ rule_sets: RuleSet[] }>("/api/rule-sets").then(body => { if (active) setNames(Object.fromEntries(body.rule_sets.map(set => [set.id, set.name]))); }).catch(() => {});
    return () => { active = false; };
  }, []);
  if (error) return <p className="error-message" role="alert">{error}</p>;
  if (!runs) return <p className="workspace-loading" role="status">Loading the saved checks…</p>;
  if (!runs.length) return <div className="notice"><h2>No checks yet</h2><p>{mayCheck ? "Run a check and it will appear here for 7 days." : "When an Analyst or Admin runs a check, it appears here for 7 days."}</p>
    {mayCheck && <div className="actions"><Link className="button" href="/demo/">Run a check</Link></div>}</div>;
  return <section className="demo" aria-labelledby="runs-title"><h2 id="runs-title">Recent checks</h2>
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Recent checks"><table><caption>The newest 50 checks. Each one is deleted after 7 days.</caption>
      <thead><tr><th scope="col">Run</th><th scope="col">When</th><th scope="col">Run by</th><th scope="col">Rules</th><th scope="col">Rows</th><th scope="col">Score</th></tr></thead>
      <tbody>{runs.map(run => <tr key={run.id}><th scope="row"><Link href={`/results/?run=${run.id}`}>Open run {run.id}</Link></th><td>{when(run.created_at)}</td><td>{run.run_by}</td><td>{["Base", ...run.rule_set_ids.map(id => names[id] ?? id)].join(" + ")}</td><td>{run.rows.toLocaleString()}</td><td><strong>{run.score.toFixed(1)}</strong></td></tr>)}</tbody></table></div></section>;
}

function OneRun({ id }: { id: string }) {
  const [result, setResult] = useState<(QualityResult & { run: Run }) | null>(null);
  const [error, setError] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    let active = true;
    apiJson<QualityResult & { run: Run }>(`/api/runs/${id}`).then(body => { if (active) setResult(body); }).catch(caught => { if (active) setError(readable(caught)); });
    return () => { active = false; };
  }, [id]);
  useEffect(() => { if (result) heading.current?.focus(); }, [result]);
  const back = <p><Link className="text-link" href="/results/">All saved checks</Link></p>;
  if (error) return <div className="demo"><p className="error-message" role="alert">{error}</p>{back}</div>;
  if (!result) return <p className="workspace-loading" role="status">Loading run {id}…</p>;
  return <section className="demo" aria-labelledby="run-title">{back}
    <div className="section-heading"><div><h2 id="run-title" ref={heading} tabIndex={-1}>Run {result.run.id}</h2>
      <p>{when(result.run.created_at)} by {result.run.run_by} · {result.file.rows.toLocaleString()} rows · {["Base", ...result.rule_sets.map(set => set.name)].join(" + ")}</p>
      <p className="small">Kept until {when(result.run.kept_until)}.</p></div></div>
    <ResultView result={result} /></section>;
}
