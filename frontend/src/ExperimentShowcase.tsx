import { useState } from "react";
import { percent } from "./Design";
import type { AdaptiveDashboard, AutoScientistComparison } from "./types";

type Arm = AutoScientistComparison["arms"]["base"];
const measures = [
  { label: "Evidence F1", value: (a: Arm) => a.critical_evidence.f1, unit: "percent" },
  { label: "Evidence precision", value: (a: Arm) => a.critical_evidence.precision, unit: "percent" },
  { label: "Evidence recall", value: (a: Arm) => a.critical_evidence.recall, unit: "percent" },
  { label: "Median generation latency", value: (a: Arm) => a.median_latency_ms, unit: "time" },
] as const;

const arms = [["base", "Original Qwen3.5-2B"], ["adapted", "ECHO-Adapt v1"]] as const;

export function ExperimentShowcase({ data }: { data: AdaptiveDashboard }) {
  const [metric, setMetric] = useState(0);
  const [exampleIndex, setExampleIndex] = useState(0);
  const run = data.training;
  const pair = data.training_comparison;
  if (!run || !pair) return null;
  const { base, adapted } = pair.arms;
  const evidenceDelta = ((adapted.critical_evidence.f1 ?? 0) - (base.critical_evidence.f1 ?? 0)) * 100;
  const latencyDelta = (1 - adapted.median_latency_ms / base.median_latency_ms) * 100;
  const review = data.history.find(item => item.validation)?.validation;
  const examples = data.recorded_extractions ?? [];
  const example = examples[exampleIndex];
  const measure = measures[metric];
  const time = measure.unit === "time";
  const limit = time ? Math.max(base.median_latency_ms, adapted.median_latency_ms, 1) : 1;
  const stages = [
    ["Organizational documents", "Source evidence"],
    ["EGER intelligence", "Deterministic findings"],
    ["Employee feedback", "Capture observations"],
    ["Administrator review", "Approve or reject"],
    ["Example curation", "Review structured targets"],
    ["Adaptive Data", review ? `${review.accepted_rows} accepted · ${review.rejected_rows} rejected` : "Recorded review"],
    ["AutoScientist", "Completed on synthetic training data"],
    ["Independent evaluation", `${pair.cases} frozen cases`],
    ["Model promotion", "Gate failed · research only"],
  ];
  return <>
    <section className="experiment-hero" aria-labelledby="experiment-title">
      <div className="experiment-tags"><span>AutoScientist · {run.status}</span><span>Research only</span></div>
      <h2 id="experiment-title">ECHO-Adapt v1</h2>
      <p>Qwen3.5-2B adapted for evidence extraction · Frozen {pair.cases}-case synthetic benchmark</p>
      <div className="experiment-kpis">
        <div><strong>+{evidenceDelta.toFixed(2)} pp</strong><span>Exact evidence F1</span></div>
        <div><strong>{latencyDelta.toFixed(2)}%</strong><span>Lower median generation latency</span></div>
        <div><strong>{percent(run.best_win_rate, 2)}</strong><span>Adaption evaluation win rate</span></div>
      </div>
    </section>
    <section className="surface analysis-panel experiment-chart" aria-label="Frozen benchmark comparison">
      <div className="section-heading"><h3>Base model vs ECHO-Adapt v1</h3>
        <label>Metric <select value={metric} onChange={event => setMetric(Number(event.target.value))}>
          {measures.map((item, index) => <option key={item.label} value={index}>{item.label}</option>)}
        </select></label>
      </div>
      <div className="experiment-bars">{arms.map(([key, label]) => {
        const value = measure.value(pair.arms[key]);
        return <div key={key} className={`experiment-bar ${key}`}>
          <span>{label}</span>
          <meter min={0} max={limit} value={value ?? 0} aria-label={`${label} ${measure.label}`} />
          <strong>{value == null ? "Unavailable" : time ? `${(value / 1000).toFixed(2)} s` : percent(value, 2)}</strong>
        </div>;
      })}</div>
      <small>{time ? `Median GPU generation time per batch of ${pair.batch_size}. Lower is better.` : "Exact evidence scores against the frozen extraction targets."}</small>
    </section>
    <section className="surface analysis-panel" aria-label="Feedback to adaptation lifecycle">
      <h3>Feedback to adaptation</h3>
      <ol className="experiment-lifecycle">{stages.map(([title, description]) =>
        <li key={title}><strong>{title}</strong><small>{description}</small></li>
      )}</ol>
      <p>The Adaptive Data review covered a separate 25-record pilot. AutoScientist trained on the {run.rows.toLocaleString()}-row synthetic corpus. Future feedback must pass review and evaluation before it can inform a new release.</p>
    </section>
    {example && <section className="surface analysis-panel" aria-label="Recorded benchmark examples">
      <div className="section-heading"><div><h3>Recorded extraction outputs</h3><p>Selected synthetic test cases from the completed benchmark.</p></div>
        <label>Example <select value={exampleIndex} onChange={event => setExampleIndex(Number(event.target.value))}>
          {examples.map((item, index) => <option key={item.id} value={index}>
            {item.mechanism === "negative" ? "Silent case" : item.mechanism[0].toUpperCase() + item.mechanism.slice(1)}
          </option>)}
        </select></label>
      </div>
      <blockquote className="experiment-source">{example.source}</blockquote>
      <div className="experiment-outputs">{arms.map(([key, label]) => {
        const item = example[key];
        return <article key={key}><h4>{label}</h4>
          <p>{item.expected ? `${item.matched}/${item.expected} exact evidence matches` : "Silent control"} · {item.unsupported} unsupported claims</p>
          <pre><code>{JSON.stringify(item.output, null, 2)}</code></pre>
        </article>;
      })}</div>
      <small>Case <code>{example.id}</code> · Recorded JSON with display formatting.</small>
    </section>}
  </>;
}
