import { useState, type FormEvent } from "react";
import { api } from "./api";
import type { ShadowDashboard, ShadowObservation } from "./types";

const fields = {
  failure_mechanism: "Failure mechanism", rejected_action: "Rejected alternative",
  dependencies: "Decision dependency", solution_mechanism: "Solution mechanism",
  preconditions: "Transfer prerequisite", operating_context: "Operating context",
  requirements: "Policy requirement", premises: "Canonical premise",
};

function CorrectionForm({ id, initialQuote, onSaved }: {
  id: string; initialQuote: string; onSaved: () => Promise<void>;
}) {
  const [field, setField] = useState("failure_mechanism");
  const [quote, setQuote] = useState(initialQuote);
  const [note, setNote] = useState("");
  const [premiseKey, setPremiseKey] = useState("");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const scalar: unknown = field === "premises" ? JSON.parse(value) : null;
      if (field === "premises" && typeof scalar !== "boolean" && typeof scalar !== "number") {
        throw new Error("Use a number, true, or false for a premise value.");
      }
      const premise = field === "premises" ? { key: premiseKey.trim(), value: scalar,
        unit: unit.trim() || null, evidence_span: quote } : undefined;
      await api.submitShadowCorrection(id, { field, quote, note, premise });
      setStatus("Correction submitted for a different reviewer.");
      await onSaved();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Correction could not be saved.");
    } finally {
      setBusy(false);
    }
  }
  return <form onSubmit={submit} className="alert-feedback">
    <label>Correct category<select value={field} onChange={e => setField(e.target.value)}>
      {Object.entries(fields).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <label>Exact source quote<textarea value={quote} onChange={e => setQuote(e.target.value)} required maxLength={900} /></label>
    <label>Correction rationale<textarea value={note} onChange={e => setNote(e.target.value)} required minLength={5} maxLength={1000} /></label>
    {field === "premises" && <div className="field-grid">
      <label>Canonical key<input value={premiseKey} onChange={e => setPremiseKey(e.target.value)} required /></label>
      <label>Value<input value={value} onChange={e => setValue(e.target.value)} required /></label>
      <label>Unit<input value={unit} onChange={e => setUnit(e.target.value)} /></label>
    </div>}
    <button className="secondary" disabled={busy}>Submit learning correction</button>
    {status && <p role="status">{status}</p>}
  </form>;
}

function Observation({ item, onSaved }: { item: ShadowObservation; onSaved: () => Promise<void> }) {
  const [quote, setQuote] = useState<string | null>(null);
  return <details>
    <summary>{item.title} · {item.status} · {item.latency_ms} ms</summary>
    <p>Stored shipping extraction: {item.shipping_version} · candidate <code>{item.candidate_sha256.slice(0, 12)}</code>
      {" · cutoff "}{new Date(item.cutoff).toLocaleString()}</p>
    {item.status === "failed" ? <p>{item.failure?.replaceAll("_", " ") ?? "Shadow worker failed."}</p> : <>
      <h4>Evidence and category differences</h4>
      {item.differences.length === 0 && <p>No evidence or category differences were recorded.</p>}
      <ul>{item.differences.map(row => <li key={row.evidence.quote}>
        <blockquote>{row.evidence.quote}</blockquote><small>{row.evidence.locator}</small>
        <p>Shipping: {row.shipping.join(", ") || "missing"} · Shadow: {row.shadow.join(", ") || "missing"}</p>
        <button type="button" className="secondary" onClick={() => setQuote(row.evidence.quote)}>Correct this evidence</button>
      </li>)}</ul>
      <h4>Premise differences</h4>
      <ul>{Object.entries(item.premises).flatMap(([side, claims]) => claims.map((claim, i) =>
        <li key={side + i}>{side === "shipping_only" ? "Shipping only" : "Shadow only"}: {claim.key}
          {" = "}{String(claim.value)} {claim.unit ?? ""} {claim.resource && " · " + claim.resource}
          <blockquote>{claim.evidence.quote}</blockquote><small>{claim.evidence.locator}</small>
          <button type="button" className="secondary" onClick={() => setQuote(claim.evidence.quote)}>Correct this premise</button>
        </li>))}</ul>
      <h4>Shadow relationships</h4>
      <ul>{item.relationships.map((edge, i) => <li key={i}>{edge.subject} · {edge.relation.replaceAll("_", " ")} · {edge.object}
        <blockquote>{edge.evidence_span}</blockquote></li>)}</ul>
      <button type="button" className="secondary" onClick={() => setQuote("")}>Add missing evidence</button>
      {quote !== null && <CorrectionForm key={quote} id={item.id} initialQuote={quote} onSaved={onSaved} />}
    </>}
  </details>;
}

export function ShadowObservations({ refreshAdaptive }: { refreshAdaptive: () => Promise<void> }) {
  const [data, setData] = useState<ShadowDashboard | null>(null);
  const [documentId, setDocumentId] = useState("");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() {
    setData(await api.shadowDashboard());
  }
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setStatus("");
    try { await fn(); }
    catch (error) { setStatus(error instanceof Error ? error.message : "Shadow action failed."); }
    finally { setBusy(false); }
  }
  return <details onToggle={e => {
    if (e.currentTarget.open && !data && !busy) void action(load);
  }}>
    <summary>Shadow-mode observations</summary>
    <p>Reviewer-requested local comparisons on consented sources. Shadow evidence stays outside verified memory and verdicts.</p>
    <p>Learning corrections require an organization-visible source and a different reviewer’s approval.</p>
    <button type="button" className="secondary" disabled={busy} onClick={() => void action(load)}>Refresh observations</button>
    {status && <p role="status">{status}</p>}
    {data && <>
      <p>{data.stats.completed} completed · {data.stats.failed} failed · {data.stats.with_disagreements} with differences
        {data.stats.median_latency_ms != null && " · median " + data.stats.median_latency_ms + " ms"}</p>
      {data.can_review && <form onSubmit={event => {
        event.preventDefault();
        void action(async () => { await api.observeShadow(documentId); await load(); });
      }}>
        <label>Source for shadow extraction<select required value={documentId} onChange={e => setDocumentId(e.target.value)}>
          <option value="">Choose a consented source</option>
          {data.documents.map(doc => <option key={doc.id} value={doc.id}>{doc.title}</option>)}
        </select></label>
        <button type="submit" disabled={busy || !documentId}>Run shadow extraction</button>
      </form>}
      {data.observations.map(item => <Observation key={item.id} item={item} onSaved={load} />)}
      {!!data.corrections.length && <h4>Shadow learning corrections</h4>}
      {data.corrections.map(item => <article key={item.id} className="adaptive-review-item">
        <p>{item.field.replaceAll("_", " ")} · {item.status}</p>
        <blockquote>{item.quote}</blockquote><p>{item.note}</p>
        {item.review_note && <p>{item.review_note}</p>}
        {data.can_review && item.status === "pending" && <div>
          <label>Review rationale<input value={notes[item.id] ?? ""} maxLength={1000}
            onChange={e => setNotes({ ...notes, [item.id]: e.target.value })} /></label>
          {(["approved", "rejected"] as const).map(decision =>
            <button type="button" className="secondary" key={decision}
              disabled={busy || (notes[item.id] ?? "").trim().length < 5}
              onClick={() => void action(async () => {
                await api.reviewShadowCorrection(item.id, decision, notes[item.id]);
                await load(); await refreshAdaptive();
              })}>{decision === "approved" ? "Approve for learning" : "Reject"}</button>)}
        </div>}
      </article>)}
    </>}
  </details>;
}
