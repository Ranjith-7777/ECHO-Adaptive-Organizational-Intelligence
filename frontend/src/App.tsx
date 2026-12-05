import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { Citation, Evaluation, IntelligenceItem, ReplayMetrics, Verdict } from "./types";

type Tab = "Workspace" | "Ask ECHO" | "Memory" | "Replay";

const initialDraft = "For the Atlas holiday launch, scale to 6 replicas with 25 connections per replica.";

const verdictLabel: Record<Verdict, string> = {
  BLOCK: "Block",
  VERIFY: "Verify first",
  PREMISE_CHANGED: "Premise changed",
  CLEAR: "Clear",
  SILENT: "Quiet",
};

function Evidence({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return <div className="evidence-stack">
    {citations.map((citation) => <details key={`${citation.document_id}-${citation.locator}`} className="evidence">
      <summary><span>Evidence</span>{citation.title}</summary>
      <blockquote>“{citation.quote}”</blockquote>
      <small>{citation.locator}</small>
    </details>)}
  </div>;
}

function StatusPill({ verdict }: { verdict: Verdict }) {
  return <span className={`status status-${verdict.toLowerCase()}`}><i />{verdictLabel[verdict]}</span>;
}

function Workspace() {
  const [draft, setDraft] = useState(initialDraft);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [ceiling, setCeiling] = useState("500");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function check() {
    setBusy(true); setError("");
    try { setEvaluation(await api.evaluate(draft)); } catch (err) { setError(err instanceof Error ? err.message : "Evaluation failed"); }
    finally { setBusy(false); }
  }

  async function answer() {
    if (!evaluation) return;
    setBusy(true); setError("");
    try { setEvaluation(await api.answer(evaluation.id, Number(ceiling))); } catch (err) { setError(err instanceof Error ? err.message : "Answer failed"); }
    finally { setBusy(false); }
  }

  return <div className="workspace-grid">
    <section className="editor-panel">
      <div className="eyebrow">ATLAS · ARCHITECTURE PROPOSAL</div>
      <h1>Decision workspace</h1>
      <p className="lede">Write the plan. ECHO quietly checks it against your organization’s evidenced memory.</p>
      <textarea aria-label="Architecture proposal" value={draft} onChange={(e) => setDraft(e.target.value)} />
      <div className="editor-footer">
        <span>{draft.length} characters</span>
        <button className="primary" onClick={check} disabled={busy}>{busy ? "Checking…" : "Check organizational memory"}</button>
      </div>
      {error && <p className="error">{error}</p>}
    </section>
    <aside className="memory-panel">
      <div className="panel-heading"><div><div className="eyebrow">ECHO GUARD</div><h2>Memory signal</h2></div>{evaluation && <StatusPill verdict={evaluation.verdict} />}</div>
      {!evaluation ? <div className="quiet-state"><div className="orb">e</div><h3>Listening quietly</h3><p>No verdict exists until you check this draft. Unrelated proposals stay silent.</p></div> : <>
        <div className={`verdict-card verdict-${evaluation.verdict.toLowerCase()}`}>
          <p>{evaluation.summary}</p>
          {evaluation.checks.map((check) => <div className="equation" key={check.family}>
            <span>{check.expression}</span><strong>{check.observed}</strong>{check.threshold && <em>limit {check.threshold}</em>}
          </div>)}
        </div>
        {evaluation.questions.map((question) => <div className="question-card" key={question.premise_key}>
          <label htmlFor="ceiling">{question.prompt}</label>
          <div className="answer-row"><input id="ceiling" type="number" value={ceiling} onChange={(e) => setCeiling(e.target.value)} /><span>{question.expected_unit}</span><button onClick={answer} disabled={busy}>Use evidence</button></div>
          <small>Try 100 to see BLOCK, or 500 to preserve the old warning as PREMISE_CHANGED.</small>
        </div>)}
        <Evidence citations={evaluation.citations} />
      </>}
    </aside>
  </div>;
}

function Ask() {
  const [question, setQuestion] = useState("Why did checkout scaling fail in Orion?");
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.ask>> | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit() { setBusy(true); try { setResult(await api.ask(question)); } finally { setBusy(false); } }
  return <section className="page-card narrow">
    <div className="eyebrow">CITED ORGANIZATIONAL ANSWERS</div><h1>Ask ECHO</h1>
    <div className="ask-box"><input aria-label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} /><button className="primary" onClick={submit}>{busy ? "Searching…" : "Ask"}</button></div>
    {result && <article className="answer"><div className="answer-mark">E</div><div><p>{result.answer}</p><Evidence citations={result.citations} /><div className="followups">{result.follow_ups.map((item) => <button key={item} onClick={() => setQuestion(item)}>{item}</button>)}</div></div></article>}
  </section>;
}

function Memory() {
  const [content, setContent] = useState("Managed services are now allowed. The policy change is effective immediately.");
  const [items, setItems] = useState<IntelligenceItem[]>([]);
  const [message, setMessage] = useState("Upload-triggered intelligence will appear here.");
  useEffect(() => { api.intelligence().then(setItems).catch(() => undefined); }, []);
  async function ingest() {
    const result = await api.ingest({ title: "Cloud policy update", team: "platform", project: "Nexus", doc_date: new Date().toISOString(), content });
    setItems(result.intelligence);
    setMessage(`${result.extracted_premises.length} premise revision(s) extracted · ${result.intelligence.length} activation(s)`);
  }
  return <section className="memory-page">
    <div className="page-card upload-card"><div className="eyebrow">ECHO VAULT</div><h1>Memory evolves; history remains.</h1><p>Paste a new organizational update. ECHO extracts supported premises and immediately checks what should reactivate.</p><textarea value={content} onChange={(e) => setContent(e.target.value)} /><button className="primary" onClick={ingest}>Ingest and analyze</button><small>{message}</small></div>
    <div className="activation-list">{items.length ? items.map((item) => <article className="activation" key={item.id}><div className="activation-top"><span className={`mechanism mechanism-${item.mechanism.toLowerCase()}`}>{item.mechanism}</span><StatusPill verdict={item.verdict} /></div><h3>{item.title}</h3><p>{item.detail}</p><div className="affected">{item.affected_ids.map((id) => <span key={id}>{id}</span>)}</div><Evidence citations={item.citations} /></article>) : <div className="empty-list">No activations yet. Ingest the policy update to exercise Rewind and Butterfly.</div>}</div>
  </section>;
}

function Replay() {
  const [metrics, setMetrics] = useState<ReplayMetrics | null>(null);
  const [busy, setBusy] = useState(false);
  async function run() { setBusy(true); try { setMetrics(await api.replay()); } finally { setBusy(false); } }
  const percentages = useMemo(() => metrics ? [{ label: "Precision", value: metrics.precision }, { label: "Recall", value: metrics.recall }, { label: "False-alarm rate", value: metrics.false_alarm_rate }] : [], [metrics]);
  return <section className="page-card">
    <div className="replay-head"><div><div className="eyebrow">TEMPORAL BACKTEST</div><h1>Replay only what ECHO knew then.</h1><p>Metrics are computed from predictions over labeled fixtures, in known-at order. They are not production claims.</p></div><button className="primary" onClick={run}>{busy ? "Replaying…" : "Run replay"}</button></div>
    {metrics ? <><div className="metric-grid">{percentages.map((metric) => <div className="metric" key={metric.label}><span>{metric.label}</span><strong>{metric.value == null ? "—" : `${Math.round(metric.value * 100)}%`}</strong></div>)}</div><div className="case-table"><div className="table-row table-head"><span>Case</span><span>Expected warning</span><span>Verdict</span><span>Result</span></div>{metrics.cases.map((item) => <div className="table-row" key={item.id}><strong>{item.id.replaceAll("_", " ")}</strong><span>{item.expected_warning ? "Yes" : "No"}</span><StatusPill verdict={item.verdict} /><span className={item.correct ? "correct" : "incorrect"}>{item.correct ? "Correct" : "Miss"}</span></div>)}</div></> : <div className="replay-empty"><div className="timeline-line" /><p>Run the replay to calculate a real confusion matrix from the current engine.</p></div>}
  </section>;
}

export default function App() {
  const [tab, setTab] = useState<Tab>("Workspace");
  const tabs: Tab[] = ["Workspace", "Ask ECHO", "Memory", "Replay"];
  return <div className="app-shell">
    <header><a className="brand" href="#"><span className="brand-mark">E</span><span><strong>ECHO</strong><small>ORGANIZATIONAL IMMUNE SYSTEM</small></span></a><nav aria-label="Primary navigation">{tabs.map((item) => <button key={item} className={tab === item ? "active" : ""} onClick={() => setTab(item)}>{item}</button>)}</nav><div className="mode"><i />Local evidence mode</div></header>
    <main>{tab === "Workspace" && <Workspace />}{tab === "Ask ECHO" && <Ask />}{tab === "Memory" && <Memory />}{tab === "Replay" && <Replay />}</main>
    <footer><span>ECHO prototype</span><span>Evidence before confidence · History before hindsight</span></footer>
  </div>;
}

