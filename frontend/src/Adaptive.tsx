import { useState, type FormEvent } from "react";
import { api } from "./api";
import { ShadowObservations } from "./Shadow";
import type { AdaptiveDashboard, FeedbackKind, FeedbackQueue, IntelligenceItem } from "./types";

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

export function AdaptiveIntelligence() {
  const [data, setData] = useState<AdaptiveDashboard | null>(null);
  const [queue, setQueue] = useState<FeedbackQueue | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true); setError("");
    try {
      const [dashboard, feedback] = await Promise.all([api.adaptiveDashboard(), api.feedback()]);
      setData(dashboard); setQueue(feedback);
    } catch (error) { setError(error instanceof Error ? error.message : "Could not load adaptive intelligence."); }
    finally { setBusy(false); }
  }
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
  const latencyScale = Math.max(1, ...arms.map(([, arm]) => arm.median_latency_ms ?? 0));
  const metrics = [
    { name: "Evidence F1", value: (arm: (typeof arms)[number][1]) => arm.critical_evidence.f1 },
    { name: "Grounded premise F1", value: (arm: (typeof arms)[number][1]) => arm.canonical_premise.f1 },
    { name: "Fully grounded outputs", value: (arm: (typeof arms)[number][1]) => arm.fully_grounded_rows / arm.examples },
    { name: "Output schema validity", value: (arm: (typeof arms)[number][1]) => arm.schema_valid_rows / arm.examples },
    { name: "Raw model schema validity", value: (arm: (typeof arms)[number][1]) => arm.raw_schema_valid_rows / arm.examples },
    { name: "Correct abstentions", value: (arm: (typeof arms)[number][1]) => arm.negative_rows ? arm.true_abstentions / arm.negative_rows : null },
    { name: "Median latency (lower is better)", value: (arm: (typeof arms)[number][1]) => arm.median_latency_ms, latency: true },
  ];
  return <details className="adaption-replay adaptive-intelligence" onToggle={e => {
    if (e.currentTarget.open && !data && !busy) void load();
  }}>
    <summary>Adaptive Intelligence</summary>
    <button className="secondary" onClick={() => void load()} disabled={busy}>{busy ? "Loading…" : "Refresh"}</button>
    {error && <p role="alert" className="error">{error}</p>}
    {data && <>
      <p>Adaption {data.connection ? "HTTP " + data.connection.http_status + " at " + data.connection.observed_at : "unverified"}
        {data.connection?.available_credits != null && " · " + data.connection.available_credits + " available credits (observed balance)"}</p>
      <p>Shipping extraction: {data.configuration} · {data.model ?? "No generation model"} · Promoted version: {data.promoted_version ?? "none"}</p>
      <h3>Dataset versions</h3>
      {data.dataset_versions.length ? <ul>{data.dataset_versions.map(item => <li key={item.version}>
        <code>{item.version.slice(0, 16)}</code> · {item.rows} rows · {item.status}
        {item.dataset_id && " · " + item.dataset_id}{item.run_id && " · " + item.run_id}
      </li>)}</ul> : <p>No new dataset version has been recorded.</p>}
      <h3>Adaption dataset contributions</h3>
      {data.history.map(item => <div key={item.run_id}>
        <p>Dataset <code>{item.dataset_id}</code> · {item.status}</p>
        <p>Run <code>{item.run_id}</code></p>
        {item.validation && <p>{item.validation.original_rows} original · {item.validation.adapted_rows} adapted · {item.validation.accepted_rows} accepted · {item.validation.rejected_rows} rejected</p>}
        {item.credit_balance_observations && <p>Observed balance {item.credit_balance_observations.before ?? "unknown"} → {item.credit_balance_observations.current} credits. Settled usage unavailable.</p>}
      </div>)}
      {benchmark && <div aria-label="Independent extraction comparison">
        <h3>Experimental independent evaluation · {benchmark.cases} cases</h3><p>{benchmark.model} · {benchmark.decoding}</p>
        {metrics.map(metric => <div className="adaptive-metric" key={metric.name}>
          <h4>{metric.name}</h4>
          {arms.map(([letter, arm]) => {
            const value = metric.value(arm);
            const display = value == null ? "Unavailable" : metric.latency ? value.toFixed(0) + " ms" : (value * 100).toFixed(1) + "%";
            return <div className="adaptive-bar-row" key={letter}><span>{letter}. {arm.name}</span>
              <meter min={0} max={metric.latency ? latencyScale : 1} value={value ?? 0} aria-label={metric.name + ", " + arm.name} />
              <strong>{display}</strong></div>;
          })}
        </div>)}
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
      </div>}
      {data.shadow_available && <ShadowObservations refreshAdaptive={load} />}
      <p>AutoScientist training is pending separate authorization and a provider quote.</p>
      <h3>Human feedback</h3>
      <p>{data.feedback.pending ?? 0} pending · {data.feedback.approved ?? 0} approved · {data.feedback.rejected ?? 0} rejected</p>
      <p>{data.candidates.pending} candidate corrections awaiting review · {data.candidates.approved} shareable approved candidates</p>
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
  </details>;
}
