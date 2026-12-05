import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import { AdaptiveIntelligence, AlertFeedback } from "./Adaptive";
import type { Citation, Department, EvaluateRequest, Evaluation, IngestRequest, IngestResponse, IntelligenceItem, MemoryDocument, PremiseAnswer, PremiseRevision, Profile, ReplayMetrics, Verdict, Visibility } from "./types";

type Tab = "Workspace" | "Ask ECHO" | "Memory" | "Replay";

const initialDraft = "For the Atlas holiday launch, scale to 6 replicas with 25 connections per replica.";

const verdictLabel: Record<Verdict, string> = {
  BLOCK: "Block",
  VERIFY: "Verify first",
  PREMISE_CHANGED: "Premise changed",
  CLEAR: "Clear",
  SILENT: "Quiet",
};

function Evidence({ citations, expanded = false }: { citations: Citation[]; expanded?: boolean }) {
  if (!citations.length) return null;
  return <div className="evidence-stack">
    {citations.map((citation) => <details key={`${citation.document_id}-${citation.locator}`} className="evidence" open={expanded || undefined}>
      <summary><span>Evidence</span>{citation.title}</summary>
      <blockquote>“{citation.quote}”</blockquote>
      <small>{[citation.department, citation.locator].filter(Boolean).join(" · ")}</small>
    </details>)}
  </div>;
}

function StatusPill({ verdict }: { verdict: Verdict }) {
  return <span className={`status status-${verdict.toLowerCase()}`}><i />{verdictLabel[verdict]}</span>;
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

const emptyCitation = { document_id: "", title: "", locator: "", quote: "" };

function VerificationForm({ question, sources, busy, onAnswer }: {
  question: Evaluation["questions"][number];
  sources: PremiseRevision[];
  busy: boolean;
  onAnswer: (answer: PremiseAnswer) => Promise<void>;
}) {
  const [value, setValue] = useState("");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [manual, setManual] = useState<Citation>(emptyCitation);
  const [error, setError] = useState("");
  const options = sources.filter((item) => item.key === question.premise_key && item.evidence?.quote.trim());
  const selected = options.find((item) => item.id === sourceId);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const numericValue = Number(value);
    const wholeConnections = question.expected_unit === "connections";
    if (!selected && (!value.trim() || !Number.isFinite(numericValue) || numericValue < 0
      || (wholeConnections && !Number.isInteger(numericValue)))) {
      setError(wholeConnections ? "Enter a non-negative whole number of connections." : "Enter a non-negative number for the premise.");
      return;
    }
    const evidence = selected?.evidence ?? {
      document_id: manual.document_id.trim(),
      title: manual.title.trim(),
      locator: manual.locator.trim(),
      quote: manual.quote,
    };
    const hasEvidence = Object.values(evidence).some((field) => field.trim());
    if (hasEvidence && !Object.values(evidence).every((field) => field.trim())) {
      setError("Enter the source ID, title, location, and a verbatim excerpt.");
      return;
    }
    const effectiveAt = effectiveDate ? new Date(`${effectiveDate}T00:00:00Z`) : null;
    if (effectiveAt && !Number.isFinite(effectiveAt.getTime())) {
      setError("Enter a valid effective date.");
      return;
    }
    setError("");
    try {
      await onAnswer({
        key: question.premise_key,
        value: selected?.value ?? numericValue,
        unit: selected ? selected.unit : question.expected_unit,
        ...(effectiveAt && { effective_at: effectiveAt.toISOString() }),
        ...(hasEvidence && { evidence }),
      });
    } catch (err) {
      setError(errorMessage(err, "Could not submit the verification answer."));
    }
  }

  return <form className="question-card form-stack" onSubmit={submit} noValidate>
    <h3>{question.prompt}</h3>
    <fieldset className="form-stack" disabled={busy}>
      {!!options.length && <label>Evidence source
        <select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
          <option value="">Enter source details</option>
          {options.map((item) => <option key={item.id} value={item.id}>{item.evidence?.title} · {String(item.value)} {item.unit}</option>)}
        </select>
      </label>}
      {!selected && <label>Answer{question.expected_unit ? ` (${question.expected_unit})` : ""}
        <input type="number" min="0" step={question.expected_unit === "connections" ? 1 : "any"} value={value} onChange={(e) => setValue(e.target.value)} />
      </label>}
      <label>Effective date (optional)<input type="date" value={effectiveDate} onChange={(e) => setEffectiveDate(e.target.value)} /></label>
      {selected?.evidence ? <Evidence citations={[selected.evidence]} expanded /> : <>
        <small>Leave source fields blank to submit a draft-only assertion. A cited answer must match an uploaded premise.</small>
        <label>Source ID<input value={manual.document_id} onChange={(e) => setManual({ ...manual, document_id: e.target.value })} /></label>
        <label>Source title<input value={manual.title} onChange={(e) => setManual({ ...manual, title: e.target.value })} /></label>
        <label>Source location<input value={manual.locator} onChange={(e) => setManual({ ...manual, locator: e.target.value })} /></label>
        <label>Source excerpt<textarea value={manual.quote} onChange={(e) => setManual({ ...manual, quote: e.target.value })} /></label>
      </>}
      <button className="primary">Submit answer</button>
    </fieldset>
    {error && <p className="error" role="alert">{error}</p>}
  </form>;
}

function IntelligenceCard({ item }: { item: IntelligenceItem }) {
  const departments = [...new Set([item.source_department, ...item.citations.map((c) => c.department)].filter(Boolean))];
  return <article className="activation">
    <div className="activation-top">
      <span className={`mechanism mechanism-${item.mechanism.toLowerCase()}`}>{item.mechanism}</span>
      {item.severity && <small>{item.severity === "warning" ? "Warning" : "Review"}</small>}
    </div>
    <h3>{item.title}</h3>
    <p>{item.detail}</p>
    {!!departments.length && <p><strong>Contributors</strong> {departments.join(", ")}</p>}
    {item.target_department && <p><strong>For</strong> {item.target_department}</p>}
    {[...(item.premise_changes ?? []), ...(item.applicability ?? [])].map((line) => <p key={line}>{line}</p>)}
    {item.recommendation && <p><strong>Next step</strong> {item.recommendation}</p>}
    {item.trigger_excerpt && <details>
      <summary>Current triggering evidence</summary>
      <blockquote>{item.trigger_excerpt}</blockquote>
    </details>}
    {!!item.dependency_paths?.length && <details>
      <summary>Dependency paths</summary>
      <ul>{item.dependency_paths.map((path) => <li key={path.join(" → ")}>{path.join(" → ")}</li>)}</ul>
    </details>}
    <Evidence citations={item.citations} />
    <AlertFeedback item={item} />
  </article>;
}

function Workspace({ uploads, developmentDemo }: { uploads: IngestResponse[]; developmentDemo?: boolean }) {
  const [draft, setDraft] = useState<EvaluateRequest>({
    project: "Atlas", service: "checkout-api", environment: "production", text: initialDraft,
  });
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [verification, setVerification] = useState<{ evaluationId: string; question: Evaluation["questions"][number] } | null>(null);
  const [checkedUploadCount, setCheckedUploadCount] = useState(0);
  const [pending, setPending] = useState<"check" | "answer" | null>(null);
  const [error, setError] = useState("");
  const [briefOpen, setBriefOpen] = useState(false);
  const [brief, setBrief] = useState<IntelligenceItem[]>([]);
  const [briefStatus, setBriefStatus] = useState("");
  const [category, setCategory] = useState("All");
  const [loadingDraft, setLoadingDraft] = useState(false);
  const draftVersion = useRef(0);

  async function refreshBrief() {
    setBriefStatus("Loading intelligence…");
    try {
      setBrief(await api.intelligence());
      setBriefStatus("");
    } catch (err) {
      setBriefStatus(errorMessage(err, "Could not load the intelligence brief."));
    }
  }

  async function loadDemoProposal() {
    setLoadingDraft(true);
    setError("");
    try {
      const docs = await api.documents("organization");
      const latest = docs.find((doc) => doc.doc_type === "proposal");
      if (!latest) throw new Error("No shared demo proposal is available. Run the dataset ingestion command.");
      const doc = await api.document(latest.id);
      draftVersion.current += 1;
      setEvaluation(null);
      setVerification(null);
      setDraft({ project: doc.project, service: doc.service ?? "partner-orders",
        environment: doc.environment ?? "production", text: doc.content });
    } catch (err) {
      setError(errorMessage(err, "Could not load the shared proposal."));
    } finally {
      setLoadingDraft(false);
    }
  }

  function edit(field: keyof EvaluateRequest, value: string) {
    draftVersion.current += 1;
    setDraft((previous) => ({ ...previous, [field]: value }));
    setEvaluation(null);
    setVerification(null);
    setError("");
  }

  async function check(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const payload = {
      project: draft.project.trim(), service: draft.service.trim(),
      environment: draft.environment.trim(), text: draft.text.trim(),
    };
    setEvaluation(null);
    if (!payload.project || !payload.service || !payload.environment || payload.text.length < 10) {
      setError("Enter a project, service, environment, and proposal of at least 10 characters.");
      return;
    }
    const version = draftVersion.current;
    setPending("check");
    setError("");
    try {
      const result = await api.evaluate(payload);
      if (version === draftVersion.current) {
        setEvaluation(result);
        setVerification(result.questions[0] ? { evaluationId: result.id, question: result.questions[0] } : null);
        setCheckedUploadCount(uploads.length);
      }
    } catch (err) {
      if (version === draftVersion.current) setError(errorMessage(err, "Could not check the draft."));
    } finally {
      setPending(null);
    }
  }

  async function answer(payload: PremiseAnswer) {
    if (!evaluation || !verification || pending) return;
    const version = draftVersion.current;
    setPending("answer");
    try {
      const result = await api.answer(verification.evaluationId, payload);
      if (version === draftVersion.current) {
        setEvaluation(result);
        if (result.answer_provenance) {
          setVerification({ ...verification, evaluationId: result.id });
        }
        setCheckedUploadCount(uploads.length);
      }
    } finally {
      setPending(null);
    }
  }

  return <div className="workspace-grid">
    <form className="editor-panel" onSubmit={check} noValidate>
      <div className="eyebrow">ARCHITECTURE PROPOSAL</div>
      <h1>Decision workspace</h1>
      <p className="lede">Write the plan. ECHO quietly checks it against your organization’s evidenced memory.</p>
      {developmentDemo && <button className="secondary load-draft" type="button" disabled={loadingDraft || pending !== null}
        onClick={() => void loadDemoProposal()}>{loadingDraft ? "Loading proposal…" : "Load shared demo proposal"}</button>}
      <div className="field-grid">
        <label>Project<input value={draft.project} onChange={(e) => edit("project", e.target.value)} /></label>
        <label>Service<input value={draft.service} onChange={(e) => edit("service", e.target.value)} /></label>
        <label>Environment<input value={draft.environment} onChange={(e) => edit("environment", e.target.value)} /></label>
      </div>
      <textarea aria-label="Architecture proposal" value={draft.text} onChange={(e) => edit("text", e.target.value)} />
      <div className="editor-footer">
        <span>{draft.text.length} characters</span>
        <button className="primary" disabled={pending !== null}>{pending === "check" ? "Checking…" : "Check organizational memory"}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
    <aside className="memory-panel">
      <div className="panel-heading"><div><div className="eyebrow">ECHO GUARD</div><h2>Memory signal</h2></div>{evaluation && <StatusPill verdict={evaluation.verdict} />}</div>
      {pending && <p role="status">{pending === "check" ? "Checking the submitted draft…" : "Submitting the verification answer…"}</p>}
      {!evaluation ? <div className="quiet-state"><div className="orb">e</div><h3>No verdict for the current draft</h3><p>Check organizational memory to evaluate this proposal.</p></div> : <>
        {checkedUploadCount !== uploads.length && <p role="status">Memory has changed since this verdict. Check again to evaluate against the latest uploads.</p>}
        <div className={`verdict-card verdict-${evaluation.verdict.toLowerCase()}`}>
          <p>{evaluation.summary}</p>
          {evaluation.checks.map((check) => <div className="equation" key={check.family}>
            <span>{check.expression}</span><strong>{check.observed}</strong>{check.threshold && <em>limit {check.threshold}</em>}
            <span>{check.passed == null ? "Pending evidence" : check.passed ? "Passed" : "Failed"}</span>
          </div>)}
        </div>
        {verification && <VerificationForm
          key={`${verification.evaluationId}-${verification.question.premise_key}-${evaluation.answered_revision_id ?? "open"}`} question={verification.question}
          sources={uploads.filter((upload) => upload.document.project === draft.project.trim())
            .flatMap((upload) => upload.extracted_premises)
            .filter(({ scope }) => (!scope.service || scope.service === draft.service.trim())
              && (!scope.environment || scope.environment === draft.environment.trim()))}
          busy={pending !== null} onAnswer={answer}
        />}
        {evaluation.answer_provenance === "user_assertion" && <p>Uses a draft-only user assertion.</p>}
        {evaluation.advisory && <p><strong>Historical advisory</strong> {evaluation.advisory}</p>}
        {evaluation.advisory_question && <p><strong>Consider verifying</strong> {evaluation.advisory_question}</p>}
        {!!(evaluation.proposed_actions?.length || evaluation.assumptions?.length) && <details>
          <summary>Draft interpretation</summary>
          {evaluation.proposed_actions?.map((action, index) => <p key={index}>Action: {action}</p>)}
          {evaluation.assumptions?.map((assumption, index) => <p key={index}>Assumption: {assumption}</p>)}
        </details>}
        <Evidence citations={evaluation.citations} />
        {!!evaluation.intelligence?.length && <section className="activation-list" aria-label="Proposal intelligence">
          {evaluation.intelligence.map((item) => <IntelligenceCard key={item.id} item={item} />)}
        </section>}
      </>}
      <details className="intelligence-brief" onToggle={(event) => {
        setBriefOpen(event.currentTarget.open);
        if (event.currentTarget.open) void refreshBrief();
      }}>
        <summary>Organizational intelligence brief</summary>
        {briefOpen && <>
          <button className="secondary" type="button" onClick={() => void refreshBrief()}>Refresh brief</button>
          {briefStatus && <p role="status">{briefStatus}</p>}
          <label className="inline-filter">Category <select value={category} onChange={(event) => setCategory(event.target.value)}>
            {["All", "ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"].map((kind) => <option key={kind}>{kind}</option>)}
          </select></label>
          {!briefStatus && !brief.some((item) => category === "All" || item.mechanism === category) && <p>No alerts in this category.</p>}
          <div className="activation-list">{brief.filter((item) => category === "All" || item.mechanism === category)
            .slice(0, 20).map((item) => <IntelligenceCard key={item.id} item={item} />)}</div>
        </>}
      </details>
    </aside>
  </div>;
}

function Ask() {
  const [question, setQuestion] = useState("Why did checkout scaling fail in Orion?");
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.ask>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [asOf, setAsOf] = useState("");
  async function submit(nextQuestion = question) {
    if (busy) return;
    setBusy(true);
    setResult(null);
    setError("");
    try {
      setQuestion(nextQuestion);
      setResult(await api.ask(nextQuestion, history, asOf ? new Date(`${asOf}T23:59:59.999Z`).toISOString() : undefined));
      setHistory((items) => [...items, nextQuestion].slice(-3));
    }
    catch (err) { setError(errorMessage(err, "Could not ask ECHO.")); }
    finally { setBusy(false); }
  }
  return <section className="page-card narrow">
    <div className="eyebrow">CITED ORGANIZATIONAL ANSWERS</div><h1>Ask ECHO</h1>
    <div className="ask-box"><input aria-label="Question" value={question} disabled={busy} onChange={(e) => { setQuestion(e.target.value); setResult(null); setError(""); }} onKeyDown={(e) => e.key === "Enter" && submit()} /><button className="primary" onClick={() => submit()} disabled={busy}>{busy ? "Searching…" : "Ask"}</button></div>
    <div className="ask-filters">
      <label>As of (UTC) <input type="date" value={asOf} disabled={busy} onChange={(e) => { setAsOf(e.target.value); setHistory([]); setResult(null); }} /></label>
      {history.length > 0 && <button type="button" className="secondary" disabled={busy} onClick={() => { setHistory([]); setResult(null); setQuestion(""); }}>New conversation</button>}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {result && <article className="answer"><div className="answer-mark">E</div><div><small>{result.mode === "llm" ? "Live model" : "Deterministic evidence search"}{result.retrieval === "pgvector" ? " · Semantic retrieval" : ""}</small><p>{result.answer}</p><Evidence citations={result.citations} /><div className="followups">{result.follow_ups.map((item) => <button key={item} onClick={() => submit(item)}>{item}</button>)}</div></div></article>}
  </section>;
}

function Memory({ active, uploads, onIngest, profile }: {
  active: boolean;
  uploads: IngestResponse[];
  onIngest: (result: IngestResponse) => void;
  profile?: Profile;
}) {
  const [fields, setFields] = useState({ title: "", team: "", project: "", service: "", environment: "", resource: "", date: "", content: "" });
  const [shareWithProvider, setShareWithProvider] = useState(false);
  const [visibility, setVisibility] = useState<Visibility>("PRIVATE");
  const [documentType, setDocumentType] = useState<IngestRequest["doc_type"]>("postmortem");
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<IntelligenceItem[]>([]);
  const [error, setError] = useState("");
  const [intelligenceError, setIntelligenceError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = uploads[0];
  const activations = [...new Map([...uploads.flatMap((upload) => upload.intelligence), ...items]
    .map((item) => [item.id, item])).values()];

  useEffect(() => {
    if (!active) return;
    let current = true;
    setIntelligenceError("");
    const refresh = () => { api.intelligence().then((result) => {
      if (current) { setItems(result); setIntelligenceError(""); }
    }).catch((err) => {
      if (current) setIntelligenceError(errorMessage(err, "Could not load Memory activations."));
    }); };
    refresh();
    const timer = profile ? window.setInterval(refresh, 15000) : undefined;
    return () => { current = false; window.clearInterval(timer); };
  }, [active, profile]);

  function edit(field: keyof typeof fields, value: string) {
    setFields((previous) => ({ ...previous, [field]: value }));
    setError("");
  }

  async function ingest(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const { title, project, team } = {
      title: fields.title.trim(), project: fields.project.trim(), team: profile && profile.mode !== "demo" ? profile.department_name : fields.team.trim(),
    };
    const date = new Date(`${fields.date}T00:00:00Z`);
    if (!title || !project || !team || !Number.isFinite(date.getTime())) {
      setError("Enter a title, project, team, and valid document date.");
      return;
    }
    if (file && fields.content.trim()) {
      setError("Choose either pasted text or a file for this upload.");
      return;
    }
    if (file && file.type !== "text/plain" && !(!file.type && /\.txt$/i.test(file.name))) {
      setError("Choose a plain-text (.txt) file.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      let content = fields.content;
      if (file) {
        try {
          content = await file.text();
        } catch {
          throw new Error("Could not read the selected file. Choose it again or paste its text.");
        }
      }
      if (content.trim().length < 10 || content.includes("\0")) {
        setError("Provide at least 10 characters of plain-text postmortem content.");
        return;
      }
      onIngest(await api.ingest({
        title, team, project, doc_date: date.toISOString(), content, doc_type: documentType,
        ...(fields.service.trim() && { service: fields.service.trim() }),
        ...(fields.environment.trim() && { environment: fields.environment.trim() }),
        ...(fields.resource.trim() && { resource: fields.resource.trim() }),
        ...(shareWithProvider && { share_with_provider: true }),
        ...(profile && profile.mode !== "demo" && { visibility }),
      }));
    } catch (err) {
      setError(errorMessage(err, "Could not ingest the postmortem."));
    } finally {
      setBusy(false);
    }
  }

  return <section className="memory-page">
    <form className="page-card upload-card" onSubmit={ingest} noValidate>
      <div className="eyebrow">ECHO VAULT</div>
      <h1>Ingest a postmortem</h1>
      <fieldset className="form-stack" disabled={busy}>
        <div className="field-grid upload-metadata">
          <label>Title<input value={fields.title} onChange={(e) => edit("title", e.target.value)} /></label>
          <label>Document type<select value={documentType} onChange={(e) => setDocumentType(e.target.value as IngestRequest["doc_type"])}>
            <option value="postmortem">Postmortem</option>
            <option value="policy">Policy or requirement</option>
            <option value="decision">Decision</option>
            <option value="proposal">Proposal</option>
            <option value="text">Other update</option>
          </select></label>
          <label>Project<input value={fields.project} onChange={(e) => edit("project", e.target.value)} /></label>
          {profile && profile.mode !== "demo" ? <label>Visibility<select value={visibility} onChange={(e) => setVisibility(e.target.value as Visibility)}>
            <option value="PRIVATE">Private · only you</option><option value="DEPARTMENT">Department · {profile.department_name}</option>
            <option value="ORGANIZATION">Organization · {profile.organization_name}</option>
          </select></label> : <label>Team<input value={fields.team} onChange={(e) => edit("team", e.target.value)} /></label>}
          <label>Document date<input type="date" value={fields.date} onChange={(e) => edit("date", e.target.value)} /></label>
          <label>Service (optional)<input value={fields.service} onChange={(e) => edit("service", e.target.value)} /></label>
          <label>Environment (optional)<input value={fields.environment} onChange={(e) => edit("environment", e.target.value)} /></label>
          <label>Resource (optional)<input value={fields.resource} onChange={(e) => edit("resource", e.target.value)} /></label>
        </div>
        <label>Postmortem text<textarea value={fields.content} onChange={(e) => edit("content", e.target.value)} /></label>
        <label>Or choose a plain-text file<input ref={fileInput} type="file" accept=".txt,text/plain" onChange={(e) => {
          setFile(e.target.files?.[0] ?? null);
          setError("");
        }} /></label>
        {file && <button type="button" className="secondary" onClick={() => {
          if (fileInput.current) fileInput.current.value = "";
          setFile(null);
          setError("");
        }}>Remove file</button>}
        <label><span><input style={{ width: "auto" }} type="checkbox" checked={shareWithProvider} onChange={(e) => setShareWithProvider(e.target.checked)} /> Allow configured provider to process this synthetic or approved document</span></label>
        <button className="primary">{busy ? "Ingesting…" : "Ingest and analyze"}</button>
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
    <div className="activation-list">
      {profile && active && <MemoryLibrary profile={profile} revision={uploads.length} />}
      {latest && <article className="activation">
        <h2>Last successful ingestion</h2>
        <p role="status">{latest.document.title} · {latest.document.project} · {latest.document.team} · {latest.document.doc_date.slice(0, 10)}</p>
        <h3>Extracted premises</h3>
        <small>{latest.mode === "llm" || latest.mode === "llm_cached" ? "Model-assisted extraction" : "Deterministic extraction"}</small>
        {!latest.extracted_premises.length && <p>The server returned no extracted premises.</p>}
        {latest.extracted_premises.map((premise) => <div className="extraction" key={premise.id}>
          <strong>{premise.key}</strong> {premise.operator} {String(premise.value)} {premise.unit}
          {premise.evidence && <Evidence citations={[premise.evidence]} expanded />}
        </div>)}
        {!!latest.flagged_new_registry_keys.length && <p>Flagged registry keys: {latest.flagged_new_registry_keys.join(", ")}</p>}
        <p>{latest.intelligence.length} activation(s) returned for this upload.</p>
      </article>}
      {intelligenceError && <p className="error" role="alert">{intelligenceError}</p>}
      {activations.length ? activations.map((item) => <IntelligenceCard key={item.id} item={item} />) : !intelligenceError && <div className="empty-list">No activations to display.</div>}
    </div>
  </section>;
}

function AdaptionReplayPanel() {
  const [report, setReport] = useState<Awaited<ReturnType<typeof api.adaptionReplay>>>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    api.adaptionReplay().then((result) => { if (current) setReport(result); })
      .catch((err) => { if (current) setError(errorMessage(err, "Could not load the Adaption evaluation.")); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, []);
  const percent = (value?: number | null) => value == null ? "—" : (value * 100).toFixed(1) + "%";
  const schema = (value?: { schema_valid_rows: number; examples: number }) =>
    value ? value.schema_valid_rows + "/" + value.examples : "—";
  const time = (value?: number | null) => value == null ? "—" : value.toFixed(0) + " ms";
  return <section className="adaption-replay" aria-labelledby="adaption-title">
    <h2 id="adaption-title">Adaption extraction evaluation</h2>
    {busy && <p role="status">Loading the recorded comparison…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!busy && !error && !report && <p>No recorded Adaption report is available.</p>}
    {report && <>
      <p>{report.status === "succeeded" ? "Adaptive Data export verified" : "Adaption status: " + report.status}
        {report.model && " · " + report.model}</p>
      {report.validation && <p>{report.validation.original_rows} original · {report.validation.adapted_rows} exported
        · {report.validation.accepted_rows} accepted · {report.validation.rejected_rows} rejected</p>}
      {!report.validation && report.observed_dataset_rows != null &&
        <p>{report.observed_dataset_rows} dataset rows reported. Export validation is pending.</p>}
      <details><summary>Dataset provenance and validation</summary>
        <dl><dt>Dataset</dt><dd>{report.dataset_id}</dd><dt>Run</dt><dd>{report.run_id}</dd>
          {report.holdout_sha256 && <><dt>Holdout SHA-256</dt><dd>{report.holdout_sha256}</dd></>}
        </dl>
        <ul>{report.configuration.map((value) => <li key={value}>{value}</li>)}</ul>
        {report.provider_quality?.score_before != null && report.provider_quality.score_after != null &&
          <p>Adaption dataset quality score {report.provider_quality.score_before} → {report.provider_quality.score_after} out of 10.</p>}
        {report.validation && <p>{report.validation.changed_accepted_targets} accepted targets changed.
          {Object.entries(report.validation.rejection_reasons).map(([reason, count]) => " " + count + " " + reason.replaceAll("_", " ") + ".")}</p>}
      </details>
      {(report.baseline || report.enhanced) ? <div className="adaption-table"><table>
        <caption>Same local model and holdout. Enhanced extraction adds retrieved few-shot examples.</caption>
        <thead><tr><th scope="col">Metric</th><th scope="col">Original</th><th scope="col">Enhanced</th></tr></thead>
        <tbody>
          <tr><th scope="row">Critical evidence F1</th><td>{percent(report.baseline?.critical_evidence.f1)}</td><td>{percent(report.enhanced?.critical_evidence.f1)}</td></tr>
          <tr><th scope="row">Grounded premise F1</th><td>{percent(report.baseline?.canonical_premise.f1)}</td><td>{percent(report.enhanced?.canonical_premise.f1)}</td></tr>
          <tr><th scope="row">Schema validity</th><td>{schema(report.baseline)}</td><td>{schema(report.enhanced)}</td></tr>
          <tr><th scope="row">Median response latency</th><td>{time(report.baseline?.median_latency_ms)}</td><td>{time(report.enhanced?.median_latency_ms)}</td></tr>
        </tbody>
      </table></div> : <p>Paired holdout results are unavailable.</p>}
      {report.baseline && report.enhanced && <details><summary>Evidence F1 by mechanism</summary><ul>
        {Object.entries(report.baseline.evidence_by_mechanism).map(([kind, score]) => <li key={kind}>
          {kind} {percent(score.f1)} → {percent(report.enhanced?.evidence_by_mechanism[kind]?.f1)}
        </li>)}
      </ul></details>}
    </>}
  </section>;
}

function Replay() {
  const [metrics, setMetrics] = useState<ReplayMetrics | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    setBusy(true);
    setMetrics(null);
    setError("");
    try { setMetrics(await api.replay()); }
    catch (err) { setError(errorMessage(err, "Could not run the replay.")); }
    finally { setBusy(false); }
  }
  const percentages = useMemo(() => metrics ? [{ label: "Precision", value: metrics.precision }, { label: "Recall", value: metrics.recall },
    { label: "F1", value: metrics.f1 }, { label: "Verdict accuracy", value: metrics.verdict_accuracy }] : [], [metrics]);
  const percent = (value?: number | null) => value == null ? "—" : `${(value * 100).toFixed(1)}%`;
  return <section className="page-card">
    <div className="replay-head"><div><div className="eyebrow">SYNTHETIC BENCHMARK</div><h1>Replay and evaluation</h1><p>Measure Guard and the five mechanisms on versioned, labeled scenarios in isolated memory.</p></div><button className="primary" onClick={run} disabled={busy}>{busy ? "Replaying…" : "Run replay"}</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {metrics ? <>
      <div className="metric-grid">{percentages.map((metric) => <div className="metric" key={metric.label}><span>{metric.label}</span><strong>{percent(metric.value)}</strong></div>)}</div>
      <p>{metrics.total} cases · {metrics.false_positives} false positives · {metrics.false_negatives} false negatives
        {metrics.median_latency_ms != null && ` · ${metrics.median_latency_ms.toFixed(2)} ms median engine latency`}</p>
      {metrics.per_mechanism && <details className="metric-detail"><summary>Per-mechanism performance</summary>
        <ul>{Object.entries(metrics.per_mechanism).map(([kind, row]) => <li key={kind}>
          <strong>{kind}</strong> · {row.true_positives} matched · {row.false_positives} FP · {row.false_negatives} FN
          · Precision {percent(row.precision)} · Recall {percent(row.recall)} · F1 {percent(row.f1)}
        </li>)}</ul>
      </details>}
      <div className="case-table"><div className="table-row table-head"><span>Case</span><span>Expected alert or warning</span><span>Output</span><span>Result</span></div>
        {metrics.cases.map((item) => <div className="table-row" key={item.id}>
          <strong>{item.id.replaceAll("_", " ")}</strong><span>{item.expected_mechanisms?.join(", ") || (item.expected_warning ? "Yes" : "No")}</span>
          <span>{item.verdict && <StatusPill verdict={item.verdict} />}{item.mechanisms?.length ? ` ${item.mechanisms.join(", ")}` : ""}</span>
          <span className={item.correct ? "correct" : "incorrect"}>{item.correct ? "Matched" : "Mismatch"}</span>
        </div>)}</div>
    </> : <div className="replay-empty"><p role="status">{busy ? "Executing the isolated scenarios…" : "Run Replay to see actual outcomes and the cases behind each metric."}</p></div>}
    <AdaptionReplayPanel />
    <AdaptiveIntelligence />
  </section>;
}

function MemoryLibrary({ profile, revision }: { profile: Profile; revision: number }) {
  const [view, setView] = useState<"personal" | "department" | "organization">("personal");
  const [documents, setDocuments] = useState<MemoryDocument[]>([]);
  const [department, setDepartment] = useState("");
  const [opened, setOpened] = useState<Awaited<ReturnType<typeof api.document>> | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const detailRequest = useRef(0);
  useEffect(() => {
    let current = true;
    setBusy(true);
    setError("");
    api.documents(view).then((result) => { if (current) setDocuments(result); })
      .catch((err) => { if (current) setError(errorMessage(err, "Could not load documents.")); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; detailRequest.current += 1; };
  }, [view, revision]);
  async function open(id: string) {
    const request = ++detailRequest.current;
    setError("");
    try {
      const result = await api.document(id);
      if (request === detailRequest.current) setOpened(result);
    } catch (err) {
      if (request === detailRequest.current) setError(errorMessage(err, "Could not open document."));
    }
  }
  return <section className="activation">
    <h2>Memory library</h2>
    <label className="memory-view">Show <select value={view} onChange={(e) => {
      setOpened(null); setDocuments([]); setDepartment(""); setView(e.target.value as typeof view);
    }}>
      <option value="personal">Personal documents</option>
      <option value="department">Department memory</option>
      <option value="organization">Shared organization memory</option>
    </select></label>
    {!!documents.length && <label className="inline-filter">Department <select value={department} onChange={(e) => setDepartment(e.target.value)}>
      <option value="">All departments</option>
      {[...new Set(documents.map((doc) => doc.team))].sort().map((name) => <option key={name}>{name}</option>)}
    </select></label>}
    {busy && <p role="status">Loading documents…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!busy && !error && !documents.length && <p>No accessible documents in this view.</p>}
    {!busy && documents.length > 0 && <ul className="memory-list">{documents.filter((doc) => !department || doc.team === department).map((doc) => <li key={doc.id}>
      <button className="secondary" onClick={() => open(doc.id)}>{doc.title}</button>
      <small>{doc.team} · {doc.doc_type} · {doc.visibility.toLowerCase()}{doc.owner_user_id === profile.id ? " · Owned by you" : ""}</small>
    </li>)}</ul>}
    {opened && <article><h3>{opened.title}</h3><pre className="source-text">{opened.content}</pre></article>}
    <RelationshipExplorer revision={revision} />
  </section>;
}

function RelationshipExplorer({ revision }: { revision: number }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Awaited<ReturnType<typeof api.relationships>> | null>(null);
  const [path, setPath] = useState("");
  const [issue, setIssue] = useState("");
  useEffect(() => {
    if (!open) return;
    let current = true;
    setData(null);
    setIssue("");
    api.relationships().then((result) => { if (current) setData(result); })
      .catch((err) => { if (current) setIssue(errorMessage(err, "Could not load knowledge relationships.")); });
    return () => { current = false; };
  }, [open, revision]);
  const activePath = path && data ? data.butterfly_paths[Number(path)] : null;
  function onPath(source: string, target: string) {
    return activePath?.some((node, index) => node === source && activePath[index + 1] === target);
  }
  return <details className="relationship-explorer" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Explore knowledge relationships</summary>
    {issue && <p role="alert" className="error">{issue}</p>}
    {open && !data && !issue && <p role="status">Loading authorized relationships…</p>}
    {data && <>
      <h3>Dependency graph</h3>
      {!!data.butterfly_paths.length && <label className="inline-filter">Highlight Butterfly path <select value={path} onChange={(event) => setPath(event.target.value)}>
        <option value="">Show all paths</option>
        {data.butterfly_paths.map((nodes, index) => <option key={index} value={index}>{nodes.join(" → ")}</option>)}
      </select></label>}
      {!data.edges.length && <p>No documented decision edges are visible to this account.</p>}
      <ul className="dependency-graph">{data.edges.map((edge) => <li key={`${edge.source}:${edge.target}:${edge.citation.locator}`}
        className={onPath(edge.source_label, edge.target_label) ? "path-highlight" : ""}>
        <div><span>{edge.source_label}</span><span aria-label="affects"> → </span><span>{edge.target_label}</span></div>
        <Evidence citations={[edge.citation]} />
      </li>)}</ul>
      <details><summary>Historical experiences ({data.experiences.length})</summary>{data.experiences.map((exp) => <article key={exp.id}>
        <h3>{exp.project}</h3><p>{exp.failure_mechanism ?? exp.solution_mechanism ?? exp.problem}</p><Evidence citations={exp.citations} />
      </article>)}</details>
      <details><summary>Premise revisions ({data.premises.length})</summary>{data.premises.map((item) => <article key={item.id}>
        <h3>{item.key}</h3><p>{String(item.value)} {item.unit} {item.valid_from && `· Effective ${item.valid_from.slice(0, 10)}`}</p>
        {item.evidence && <Evidence citations={[item.evidence]} />}
      </article>)}</details>
      <details><summary>Rejected alternatives ({data.alternatives.length})</summary>{data.alternatives.map((item) => <article key={item.id}>
        <h3>{item.title}</h3><p>{item.project}</p><Evidence citations={[item.citation]} />
      </article>)}</details>
    </>}
  </details>;
}

function AIStatus() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.aiStatus>> | null>(null);
  const [error, setError] = useState("");
  function refresh() {
    setError("");
    api.aiStatus().then(setStatus).catch((err) => setError(errorMessage(err, "Could not load AI status.")));
  }
  return <section className="org-overview">
    <button className="secondary" aria-expanded={open} onClick={() => { if (!open) refresh(); setOpen(!open); }}>AI status</button>
    {open && <div className="org-content">
      {error && <p className="error" role="alert">{error}</p>}
      {!error && !status && <p role="status">Loading provider status…</p>}
      {status && (["generation", "embedding"] as const).map((key) => {
        const info = status[key];
        return <article key={key}>
          <h3>{key === "generation" ? "Generation" : "Embeddings"}</h3>
          <p>{[info.provider, info.model, info.state].filter(Boolean).join(" · ")}</p>
          <p>Fallback: {info.fallback}</p>
          {info.last_success_at && <p>Last success: {info.last_operation} · {new Date(info.last_success_at).toLocaleTimeString()}
            {info.latency_ms != null ? ` · ${info.latency_ms} ms` : ""}{info.tokens != null ? ` · ${info.tokens} tokens` : ""}</p>}
          {key === "embedding" && <p>{status.semantic_index_available ? "Accessible semantic index available" : "No accessible semantic index"}</p>}
        </article>;
      })}
      {status && <button className="secondary" onClick={refresh}>Refresh AI status</button>}
    </div>}
  </section>;
}

function OrganizationOverview() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<{ departments: Department[]; members: Profile[] } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    let current = true;
    setError("");
    Promise.all([api.organization(), api.members()]).then(([org, members]) => {
      if (current) setData({ departments: org.departments, members });
    }).catch((err) => { if (current) setError(errorMessage(err, "Could not load the organization.")); });
    return () => { current = false; };
  }, [open]);
  return <section className="org-overview">
    <button className="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>Organization overview</button>
    {open && <div className="org-content">
      {error && <p role="alert" className="error">{error}</p>}
      {!data && !error && <p role="status">Loading organization…</p>}
      {data && !data.departments.length && <p>No departments are registered for this demo.</p>}
      {data?.departments.map((dept) => <article key={dept.id}>
        <h3>{dept.name}</h3><p>{dept.description}</p>
        {data.members.filter((member) => member.department_id === dept.id).map((member) =>
          <p key={member.id}>{member.display_name}{member.role === "organization_admin" ? " · Admin" : ""}</p>)}
      </article>)}
    </div>}
  </section>;
}

export default function App({ profile, onLogout }: { profile?: Profile; onLogout?: () => Promise<void> } = {}) {
  const [tab, setTab] = useState<Tab>("Workspace");
  const [uploads, setUploads] = useState<IngestResponse[]>([]);
  const [logoutError, setLogoutError] = useState("");
  const tabs: Tab[] = ["Workspace", "Ask ECHO", "Memory", "Replay"];
  return <div className="app-shell">
    <header><a className="brand" href="#"><span className="brand-mark">E</span><span><strong>ECHO</strong><small>{profile?.organization_name ?? "ADAPTIVE ORGANIZATIONAL INTELLIGENCE"}</small></span></a><nav aria-label="Primary navigation">{tabs.map((item) => <button key={item} className={tab === item ? "active" : ""} aria-current={tab === item ? "page" : undefined} onClick={() => setTab(item)}>{item}</button>)}</nav>{profile && <div className="account">
      {profile.avatar_url ? <img src={profile.avatar_url} alt="" referrerPolicy="no-referrer" /> : <span className="account-initial">{profile.display_name[0]}</span>}
      <span><strong>{profile.display_name}</strong><small>{profile.department_name}</small></span>
      <button className="secondary" onClick={() => onLogout?.().catch((err) => setLogoutError(errorMessage(err, "Could not sign out.")))}>Sign out</button>
    </div>}</header>
    <main>
      {logoutError && <p className="error" role="alert">{logoutError}</p>}
      <div hidden={tab !== "Workspace"}>{profile && <div className="workspace-overviews"><OrganizationOverview /><AIStatus /></div>}<Workspace uploads={uploads} developmentDemo={profile?.mode === "department_demo"} /></div>
      {tab === "Ask ECHO" && <Ask />}
      <div hidden={tab !== "Memory"}><Memory active={tab === "Memory"} uploads={uploads} profile={profile} onIngest={(result) => setUploads((previous) => [result, ...previous])} /></div>
      {tab === "Replay" && <Replay />}
    </main>
    <footer><span>ECHO prototype</span><span>Evidence before confidence · History before hindsight</span></footer>
  </div>;
}

