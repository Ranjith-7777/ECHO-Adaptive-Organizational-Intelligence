import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { ShadowObservations } from "./Shadow";
import { Empty, Loading, percent } from "./Design";
import { FeedbackFlow } from "./Visuals";
import { ExperimentShowcase } from "./ExperimentShowcase";
import type { AdaptiveDashboard, AutoScientistComparison, AutoScientistTraining, FeedbackKind, FeedbackQueue, IntelligenceItem } from "./types";

const trainingMetrics = [
  ["loss", "Training loss"], ["eval_loss", "Validation loss"],
  ["learning_rate", "Learning rate"], ["grad_norm", "Gradient norm"],
] as const;

function TrainingCurves({ run }: { run: AutoScientistTraining }) {
  return <div className="analysis-metrics">{trainingMetrics.map(([key, label]) => {
    const points = run.history.flatMap(row => row[key] == null ? [] : [[row.step, row[key]] as const]);
    if (!points.length) return null;
    const maximum = Math.max(...points.map(([, value]) => value)) || 1;
    const coordinates = points.map(([step, value]) => [
      8 + 224 * step / Math.max(run.global_step, 1), 64 - 52 * value / maximum,
    ]);
    const [step, last] = points[points.length - 1];
    return <figure className="adaptive-metric" key={key} style={{ margin: 0 }}>
      <figcaption>{label}</figcaption>
      <svg role="img" aria-label={label + " by global step"} viewBox="0 0 240 72" width="100%">
        <path d="M8 12V64H232" stroke="currentColor" opacity=".3" fill="none" />
        <polyline points={coordinates.map(([x, y]) => x + "," + y).join(" ")}
          stroke="currentColor" strokeWidth="1.5" fill="none" />
        {coordinates.map(([x, y], index) => <circle key={index} cx={x} cy={y} r={points.length < 8 ? 2.5 : 0.8} fill="currentColor">
          <title>{`Step ${points[index][0]}: ${points[index][1]}`}</title>
        </circle>)}
      </svg>
      <small>Step {step} · {last.toPrecision(4)}</small>
    </figure>;
  })}</div>;
}

function AutoScientistPanel({ data }: { data: AdaptiveDashboard }) {
  const run = data.training;
  const paired = data.training_comparison;
  if (!run) return null;
  const parameters = run.hyperparameters;
  return <section className="surface analysis-panel" aria-label="AutoScientist experiment">
    <h3>ECHO-Adapt v1</h3>
    <p>{run.base_model} · {run.rows.toLocaleString()} synthetic training rows · {run.global_step} steps</p>
    <p>SFT with LoRA · rank {parameters.lora_r}, alpha {parameters.lora_alpha} · {parameters.n_epochs} epochs ·
      learning rate {parameters.learning_rate}</p>
    <p>Adaption win rate {percent(run.best_win_rate)} · {run.iterations_completed}/{run.max_iterations} iterations ·
      {" "}{run.credits_available.toLocaleString()} credits observed {new Date(run.observed_at).toLocaleDateString()}</p>
    <p>Training cost: 0 credits, covered by the AutoScientist voucher.</p>
    <details><summary>Model, run and checkpoint</summary>
      <p>Model <code>{run.model}</code></p><p>Run <code>{run.run_id}</code></p>
      <p>Dataset <code>{run.dataset_id}</code></p>
      <p>{run.checkpoint.format} · {run.checkpoint.tensor_count} tensors</p>
      <p>SHA-256 <code>{run.checkpoint.sha256}</code></p>
    </details>
    <details><summary>Training dataset audit</summary>
      {run.dataset_export?.exact_original_pairs_match && <p>All exported original pairs matched the frozen upload.</p>}
      <p>Mean whitespace-delimited length: {run.word_counts.prompt.mean} words per prompt
        and {run.word_counts.completion.mean} per completion.</p>
    </details>
    <h4>Training and validation curves</h4>
    <TrainingCurves run={run} />
    <h4>Frozen independent benchmark</h4>
    {paired ? <div className="adaption-table"><table>
      <caption>{paired.cases} cases · batch size {paired.batch_size} · public Qwen revision</caption>
      <thead><tr><th scope="col">Metric</th><th scope="col">Base</th><th scope="col">Adapted</th></tr></thead>
      <tbody>{([
        ["Evidence precision", (arm) => percent(arm.critical_evidence.precision, 2)],
        ["Evidence recall", (arm) => percent(arm.critical_evidence.recall, 2)],
        ["Evidence F1", (arm) => percent(arm.critical_evidence.f1, 2)],
        ["Macro F1 across positive mechanisms", (arm) => percent(arm.macro_positive_mechanism_f1)],
        ["Grounded premise F1", (arm) => percent(arm.canonical_premise.f1)],
        ["JSON validity", (arm) => percent(arm.json_valid_rows / paired.cases)],
        ["Valid extraction schema", (arm) => `${arm.raw_schema_valid_rows}/${paired.cases}`],
        ["Fully grounded rows", (arm) => percent(arm.fully_grounded_rows / paired.cases)],
        ["Nonempty extractions on silent cases", (arm) => percent(arm.false_interventions / arm.silent_cases)],
        ["Unsupported claims", (arm) => `${arm.unsupported_claims}/${arm.measurable_claims}`],
        ["Correct abstentions", (arm) => `${arm.true_abstentions}/${arm.negative_rows}`],
        ["Median batch latency", (arm) => (arm.median_latency_ms / 1000).toFixed(2) + " s"],
      ] satisfies [string, (arm: AutoScientistComparison["arms"]["base"]) => string][]).map(([label, value]) =>
        <tr key={label}><th scope="row">{label}</th><td>{value(paired.arms.base)}</td><td>{value(paired.arms.adapted)}</td></tr>
      )}</tbody>
    </table></div> : <p>Awaiting paired benchmark results.</p>}
    {paired?.eger_replay && <div className="adaption-table"><table>
      <caption>EGER synthetic replay · mechanism F1</caption>
      <thead><tr><th scope="col">Mechanism</th><th scope="col">Deterministic</th>
        <th scope="col">With base</th><th scope="col">With adapted</th></tr></thead>
      <tbody>{Object.entries(paired.eger_replay.deterministic.per_mechanism).map(([kind, result]) =>
        <tr key={kind}><th scope="row">{kind}</th><td>{percent(result.f1)}</td>
          <td>{percent(paired.eger_replay?.base.per_mechanism[kind]?.f1)}</td>
          <td>{percent(paired.eger_replay?.adapted.per_mechanism[kind]?.f1)}</td></tr>
      )}<tr><th scope="row">Exact replay outcomes</th>
        {(["deterministic", "base", "adapted"] as const).map(arm => {
          const result = paired.eger_replay?.[arm];
          return <td key={arm}>{result ? `${result.cases.filter(row => row.correct).length}/${result.total}` : "Unavailable"}</td>;
        })}
      </tr></tbody>
    </table>
      {paired.eger_replay.adapted.cases.some(row => row.id === "incompatible_solution" && !row.condition_verified) &&
        <p>The adapted arm emitted the Bridge alert without the expected incompatibility warning.</p>}
    </div>}
    <p>Promotion gate failed. Production shadow deployment is disabled for this checkpoint. Deterministic EGER is authoritative.</p>
    <p>Three Blindspot evidence targets were missed. Both comparison arms used the same public Qwen revision. Exact equivalence with Adaption’s Together training checkpoint is unverified.</p>
  </section>;
}

const kinds: Record<FeedbackKind, string> = {
  useful: "Useful alert", irrelevant: "Irrelevant alert", incorrect_evidence: "Incorrect evidence",
  premise_correction: "Correct a premise", missing_experience: "Missing historical experience",
  corrected_explanation: "Correct the explanation",
};

export function AlertFeedback({ item }: { item: IntelligenceItem }) {
  const [kind, setKind] = useState<FeedbackKind>("useful");
  const [explanation, setExplanation] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [quote, setQuote] = useState("");
  const [key, setKey] = useState("");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      const evidence = kind !== "useful" && kind !== "irrelevant" && documentId.trim() && quote.trim()
        ? { document_id: documentId.trim(), quote } : undefined;
      let premise;
      if (kind === "premise_correction") {
        const scalar: unknown = JSON.parse(value);
        if (typeof scalar !== "number" && typeof scalar !== "boolean") throw new Error("Use a number or true/false.");
        premise = { key: key.trim(), value: scalar, unit: unit.trim() || null, evidence_span: quote };
      }
      const record = await api.submitAlertFeedback(item.id, { kind, explanation, evidence, premise });
      setStatus("Feedback saved · " + record.status);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Feedback could not be saved.");
    } finally {
      setBusy(false);
    }
  }
  return <details className="alert-feedback">
    <summary>Give feedback</summary>
    <form onSubmit={submit}>
      <label>Feedback type<select value={kind} onChange={(e) => setKind(e.target.value as FeedbackKind)}>
        {Object.entries(kinds).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select></label>
      <label>Explanation<textarea value={explanation} maxLength={2000} onChange={e => setExplanation(e.target.value)} /></label>
      {kind !== "useful" && kind !== "irrelevant" && <>
        {!!item.citations.length && <label>Use alert citation<select value="" onChange={e => {
          if (e.target.value === "") return;
          const citation = item.citations[Number(e.target.value)];
          setDocumentId(citation.document_id); setQuote(citation.quote);
        }}>
          <option value="">Choose a source</option>
          {item.citations.map((citation, index) => <option key={index} value={index}>{citation.title}</option>)}
        </select></label>}
        <label>Evidence document ID<input value={documentId} onChange={e => setDocumentId(e.target.value)} /></label>
        <label>Verbatim evidence quote<textarea value={quote} onChange={e => setQuote(e.target.value)} /></label>
      </>}
      {kind === "premise_correction" && <div className="field-grid">
        <label>Premise key<input value={key} onChange={e => setKey(e.target.value)} required /></label>
        <label>Value<input value={value} onChange={e => setValue(e.target.value)} required placeholder="125 or true" /></label>
        <label>Unit<input value={unit} onChange={e => setUnit(e.target.value)} placeholder="connections" /></label>
      </div>}
      <button className="secondary" disabled={busy}>{busy ? "Saving…" : "Submit feedback"}</button>
      {status && <p role="status">{status}</p>}
    </form>
  </details>;
}

export function AdaptiveIntelligence({ standalone = false }: { standalone?: boolean } = {}) {
  const [data, setData] = useState<AdaptiveDashboard | null>(null);
  const [queue, setQueue] = useState<FeedbackQueue | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true); setError("");
    try {
      const [dashboard, feedback] = await Promise.all([api.adaptiveDashboard(), api.feedback()]);
      setData(dashboard); setQueue(feedback);
    } catch (error) { setError(error instanceof Error ? error.message : "Could not load adaptive intelligence."); }
    finally { setBusy(false); }
  }, []);
  useEffect(() => { if (standalone) void load(); }, [standalone, load]);
  async function review(id: string, decision: "approved" | "rejected") {
    setBusy(true); setError("");
    try {
      await api.reviewFeedback(id, decision, notes[id] ?? "");
      await load();
    } catch (error) { setError(error instanceof Error ? error.message : "Review failed."); }
    finally { setBusy(false); }
  }
  async function exportCandidates() {
    try {
      const rows = await api.feedbackCandidates();
      const href = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = href; link.download = "reviewed-echo-candidates.json"; link.click();
      URL.revokeObjectURL(href);
    } catch (error) { setError(error instanceof Error ? error.message : "Candidate export failed."); }
  }
  const benchmark = data?.benchmark;
  const arms = Object.entries(benchmark?.arms ?? {});
  const comparison = benchmark?.development_reference ? [
    ["Evidence precision", benchmark.development_reference.critical_evidence.precision, arms[0]?.[1].critical_evidence.precision],
    ["Evidence recall", benchmark.development_reference.critical_evidence.recall, arms[0]?.[1].critical_evidence.recall],
    ["Evidence F1", benchmark.development_reference.critical_evidence.f1, arms[0]?.[1].critical_evidence.f1],
    ["Grounded premise F1", benchmark.development_reference.canonical_premise.f1, arms[0]?.[1].canonical_premise.f1],
  ] as const : [];
  const latencyScale = Math.max(1, ...arms.map(([, arm]) => arm.median_latency_ms ?? 0));
  const metrics = [
    { name: "Evidence precision", value: (arm: (typeof arms)[number][1]) => arm.critical_evidence.precision },
    { name: "Evidence recall", value: (arm: (typeof arms)[number][1]) => arm.critical_evidence.recall },
    { name: "Evidence F1", value: (arm: (typeof arms)[number][1]) => arm.critical_evidence.f1 },
    { name: "Grounded premise F1", value: (arm: (typeof arms)[number][1]) => arm.canonical_premise.f1 },
    { name: "Fully grounded outputs", value: (arm: (typeof arms)[number][1]) => arm.fully_grounded_rows / arm.examples },
    { name: "Output schema validity", value: (arm: (typeof arms)[number][1]) => arm.schema_valid_rows / arm.examples },
    { name: "Raw model schema validity", value: (arm: (typeof arms)[number][1]) => arm.raw_schema_valid_rows / arm.examples },
    { name: "Correct abstentions", value: (arm: (typeof arms)[number][1]) => arm.negative_rows ? arm.true_abstentions / arm.negative_rows : null },
    { name: "Median latency (lower is better)", value: (arm: (typeof arms)[number][1]) => arm.median_latency_ms, latency: true },
  ];
  const panel = <>
    <div className="section-heading"><h2>Evaluation and review</h2>
      <button className="secondary" onClick={() => void load()} disabled={busy}>{busy ? "Loading…" : "Refresh"}</button></div>
    {error && <p role="alert" className="error">{error}</p>}
    {busy && !data && <Loading label="Loading evaluation and review data…" />}
    {data && <>
      <ExperimentShowcase data={data} />
      <div className="model-status">
        <article><small>Shipping configuration</small><strong>{data.configuration}</strong><span>{data.model ?? "No generation model"}</span></article>
        <article><small>Model registry</small><strong>{data.promoted_version ?? "No promoted version"}</strong>
          {benchmark?.frozen_candidate_sha256 && <span>Frozen candidate <code>{benchmark.frozen_candidate_sha256.slice(0, 12)}</code></span>}</article>
        <article><small>AutoScientist training</small><strong>{data.training?.status ?? "No recorded run"}</strong>
          {data.training && <span>Adaption evaluation · {percent(data.training.best_win_rate)} win rate</span>}</article>
      </div>
      <AutoScientistPanel data={data} />
      {benchmark && <section className="surface analysis-panel" aria-label="Independent extraction comparison">
        <div className="section-heading"><div><h3>Independent extraction</h3><p>{benchmark.model} · {benchmark.cases} recorded cases</p></div><span className="tag">Experimental</span></div>
        {!!comparison.length && <>
          <div className="comparison-legend"><span>Development</span><span>Independent</span></div>
          <div className="score-comparison">{comparison.map(([label, development, independent]) => <div className="comparison-row" key={label}>
            <h4>{label}</h4>
            {([["Development", development], ["Independent", independent]] as const).map(([split, value]) => <div className={`comparison-track ${split.toLowerCase()}`} key={split}>
              {value != null ? <meter min={0} max={1} value={value} aria-label={`${label} · ${split}`} /> : <span aria-label={`${label} · ${split} unavailable`} />}
              <strong>{percent(value)}</strong>
            </div>)}
          </div>)}</div>
        </>}
        <details className="metric-detail" open={!comparison.length || undefined}><summary>Extraction metrics and decoding</summary>
        <p className="muted">{benchmark.decoding}</p>
        <div className="analysis-metrics">{metrics.map(metric => <div className="adaptive-metric" key={metric.name}>
          <h4>{metric.name}</h4>
          {arms.map(([letter, arm]) => {
            const value = metric.value(arm);
            const display = value == null ? "Unavailable" : metric.latency ? value.toFixed(0) + " ms" : (value * 100).toFixed(1) + "%";
            return <div className="adaptive-bar-row" key={letter}><span>{letter}. {arm.name}</span>
              <meter min={0} max={metric.latency ? latencyScale : 1} value={value ?? 0} aria-label={metric.name + ", " + arm.name} />
              <strong>{display}</strong></div>;
          })}
        </div>)}</div></details>
        <details><summary>Evidence F1 by mechanism</summary>
          <div className="adaption-table"><table><thead><tr><th scope="col">Mechanism</th>
            {arms.map(([letter]) => <th scope="col" key={letter}>{letter}</th>)}
          </tr></thead><tbody>
            {Object.keys(arms[0]?.[1].evidence_by_mechanism ?? {}).map(kind => <tr key={kind}>
              <th scope="row">{kind}</th>{arms.map(([letter, arm]) => {
                const value = arm.evidence_by_mechanism[kind]?.f1;
                return <td key={letter}>{value == null ? "—" : (100 * value).toFixed(1) + "%"}</td>;
              })}
            </tr>)}
          </tbody></table></div>
        </details>
      </section>}
      {!benchmark && <Empty title="No recorded independent evaluation is available" />}
      <details className="research-details"><summary>Adaption data and example comparison</summary>
        <p className="muted">Adaption {data.connection ? "HTTP " + data.connection.http_status + " at " + data.connection.observed_at : "unverified"}
          {data.connection?.available_credits != null && " · " + data.connection.available_credits + " available credits (observed balance)"}</p>
        <h3>Dataset versions</h3>
        {data.dataset_versions.length ? <ul>{data.dataset_versions.map(item => <li key={item.version}>
          <code>{item.version.slice(0, 16)}</code> · {item.rows} rows · {item.status}
          {item.dataset_id && " · " + item.dataset_id}{item.run_id && " · " + item.run_id}</li>)}</ul> : <p>No new dataset version has been recorded.</p>}
        {data.history.map(item => <article className="research-record" key={item.run_id}>
          <h3>Reviewed Adaptive Data export</h3><p>Dataset <code>{item.dataset_id}</code> · {item.status}</p>
          <p>Run <code>{item.run_id}</code></p>
          {item.validation && <p>{item.validation.original_rows} original · {item.validation.adapted_rows} adapted · {item.validation.accepted_rows} accepted · {item.validation.rejected_rows} rejected</p>}
          {item.credit_balance_observations && <p>Observed balance {item.credit_balance_observations.before ?? "unknown"} → {item.credit_balance_observations.current} credits. Settled usage unavailable.</p>}
        </article>)}
        {benchmark?.historical_15_case_comparison && <div className="adaption-table"><table>
          <caption>Archived Adaption ablation · {benchmark.historical_15_case_comparison.cases} cases</caption>
          <thead><tr><th scope="col">Configuration</th><th scope="col">Evidence F1</th><th scope="col">Premise F1</th></tr></thead>
          <tbody>{Object.entries(benchmark.historical_15_case_comparison.arms).map(([id, arm]) =>
            <tr key={id}><th scope="row">{arm.name}</th><td>{percent(arm.critical_evidence.f1)}</td><td>{percent(arm.canonical_premise.f1)}</td></tr>)}</tbody>
        </table></div>}
        {benchmark?.frozen_candidate_sha256 && <p className="muted">The recorded 60-case development ablation found 76/83 exact targets without examples and 75/83 with either matched original or Adaption-export examples. Both example arms used identical normalized content.</p>}
      </details>
      {data.shadow_available && <ShadowObservations refreshAdaptive={load} />}
      <section className="surface analysis-panel">
        <div className="section-heading"><div><h3>Human feedback</h3><p>{data.candidates.pending} candidate corrections awaiting review</p></div></div>
        <FeedbackFlow pending={data.feedback.pending ?? 0} approved={data.feedback.approved ?? 0}
          rejected={data.feedback.rejected ?? 0} shareable={data.candidates.approved} />
      </section>
      {queue?.can_review && <button className="secondary" onClick={() => void exportCandidates()}>Download reviewed candidates</button>}
      {queue?.items.map(item => <article key={item.id} className="adaptive-review-item">
        <h4>{kinds[item.kind]} · {item.status}</h4><p>{item.original_prediction.title}</p>
        <p>{item.correction.explanation}</p>
        {item.correction.premise && <p>{item.correction.premise.key} = {String(item.correction.premise.value)} {item.correction.premise.unit}</p>}
        {item.evidence.map(cite => <blockquote key={cite.document_id}>{cite.quote}</blockquote>)}
        {queue.can_review && item.status === "pending" && <>
          <label>Review rationale<input value={notes[item.id] ?? ""} onChange={e => setNotes({ ...notes, [item.id]: e.target.value })} /></label>
          <button className="secondary" onClick={() => void review(item.id, "approved")} disabled={busy}>Approve review</button>
          <button className="secondary" onClick={() => void review(item.id, "rejected")} disabled={busy}>Reject feedback</button>
        </>}
      </article>)}
    </>}
  </>;
  return standalone ? <div className="surface dashboard-panel adaptive-intelligence">{panel}</div>
    : <details className="adaption-replay adaptive-intelligence" onToggle={e => {
      if (e.currentTarget.open && !data && !busy) void load();
    }}><summary>Adaptive Intelligence</summary>{panel}</details>;
}
