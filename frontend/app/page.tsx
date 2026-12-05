import HealthStatus from "./health-status";

export default function Home() {
  return <main id="main">
    <section className="hero">
      <p className="eyebrow">Better data. Better decisions.</p>
      <h1>Find the bad data costing you money.<br /><span>Fix it. Keep it fixed.</span></h1>
      <p className="intro">HOPn DataTrust helps organisations uncover data and process problems, resolve their causes, and maintain quality over time.</p>
      <a className="button" href="#approach">Explore the approach</a>
    </section>
    <section id="approach" className="approach" aria-label="Our approach">
      <article><h2>Find</h2><p>Data &amp; Process Audit</p><p>Understand where quality breaks down and what to prioritise.</p></article>
      <article><h2>Fix</h2><p>Fix &amp; Automate</p><p>Resolve recurring problems and build checks into everyday work.</p></article>
      <article><h2>Keep fixed</h2><p>Continuous Quality</p><p>Monitor changes and catch problems before they spread.</p></article>
    </section>
    <aside className="preview"><h2>Data Quality Check</h2><p>The upload demo is planned for the next step. This preview verifies the website and API connection.</p><HealthStatus /></aside>
  </main>;
}
