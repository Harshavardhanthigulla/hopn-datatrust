import type { QualityResult } from "../lib/quality-types";

const dimensions = [
  { title: "Completeness", description: "Are the expected cells filled?", codes: ["MISSING_VALUES"], labels: ["Missing cells"], cap: 30 },
  { title: "Duplicates", description: "Repeated records and possible matches.", codes: ["EXACT_DUPLICATES", "FUZZY_DUPLICATES"], labels: ["Exact duplicates", "Suspected duplicates"], cap: 25 },
  { title: "Validity", description: "Do values follow their detected format?", codes: ["INVALID_VALUES"], labels: ["Invalid values"], cap: 30 },
  { title: "Consistency", description: "Are categories written consistently?", codes: ["INCONSISTENT_VALUES"], labels: ["Inconsistent values"], cap: 15 },
];

export default function Scorecard({ result }: { result: QualityResult }) {
  const layers = result.deductions.filter(d => d.layer !== "Base");
  const total = result.deductions.reduce((sum, d) => sum + d.points, 0);
  return <>
    <div className="score-overview">
      <div className="score-block"><span className="eyebrow">Overall quality</span><div><span className="score">{result.score.toFixed(1)}</span><span className="score-denominator"> / 100</span></div><meter min={0} max={100} value={result.score} aria-label="Overall quality score" /></div>
      <div className="score-explained"><h3>A score you can trace.</h3><p>Every point lost is explained below. The checks assess your original file; the cleaned download is a separate output.</p><div className="score-equation"><span>100 <small>starting score</small></span><b>−</b><span>{total.toFixed(1)} <small>points deducted</small></span><b>=</b><span>{result.score.toFixed(1)} <small>final score</small></span></div><p className="small">Illustrative thresholds, not a measure of business correctness. A check with nothing eligible is not assessed.</p></div>
    </div>
    <div className="metric-grid">{dimensions.map(dimension => {
      const deductions = dimension.codes.map(code => result.deductions.find(d => d.code === code)!);
      const points = deductions.reduce((sum, d) => sum + d.points, 0);
      return <article className="metric-card" key={dimension.title}>
        <div className="metric-heading"><h3>{dimension.title}</h3><p>{dimension.description}</p></div>
        <div className="metric-body">{deductions.map((d, index) => <div className="metric-detail" key={d.code}><div className="metric-rate"><span>{dimension.labels[index]}</span><strong>{d.assessed ? `${(d.rate * 100).toFixed(1)}%` : "Not assessed"}</strong></div><p>{d.assessed ? `${d.count.toLocaleString()} of ${d.denominator.toLocaleString()} eligible ${d.code === "MISSING_VALUES" ? "cells" : d.code.includes("DUPLICATES") ? "rows" : "values"}` : "No eligible values"}</p><p className="reason-code"><code>{d.code}</code><span>−{d.points.toFixed(1)} pts</span></p></div>)}</div>
        <div className="metric-total"><span>Deduction</span><strong>{points.toFixed(1)} <small>/ {dimension.cap} pts max</small></strong></div>
      </article>;
    })}</div>
    {layers.length > 0 && <div className="layer-scores">{layers.map(d => <article key={d.code}>
      <div><h3>{d.check}</h3><p className="small">{d.assessed ? `${(d.critical ?? 0).toLocaleString()} critical and ${(d.warning ?? 0).toLocaleString()} warning failures in ${d.denominator.toLocaleString()} values checked` : "Not assessed: no rule fits the columns of this file"}</p></div>
      <p><strong>−{d.points.toFixed(1)}</strong> <span className="small">/ {d.max_points} pts max</span></p>
    </article>)}</div>}
  </>;
}
