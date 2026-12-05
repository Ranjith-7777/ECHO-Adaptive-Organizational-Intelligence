import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Activity, ArrowRight, FileText, GitFork, Radio, RefreshCw } from "lucide-react";
import { api } from "./api";
import { Empty, Loading, Mechanism, StatusPill, formatDate, percent } from "./Design";
import type { Evaluation, MemoryDocument, Profile, ReplayMetrics } from "./types";

interface Snapshot {
  sources?: MemoryDocument[];
  findings?: Awaited<ReturnType<typeof api.intelligence>>;
  relationships?: Awaited<ReturnType<typeof api.relationships>>;
  organization?: Awaited<ReturnType<typeof api.organization>>;
  benchmark?: NonNullable<Awaited<ReturnType<typeof api.adaptiveDashboard>>["benchmark"]>;
  failures: number;
}

export function Overview({ profile, revision, checks, replay, navigate, children }: {
  profile?: Profile; revision: number; checks: Evaluation[]; replay: ReplayMetrics | null;
  navigate: (tab: "Workspace" | "Memory" | "Intelligence" | "Replay" | "Adaptive Intelligence") => void;
  children?: ReactNode;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (!profile) { setLoading(false); return; }
    let live = true;
    setLoading(true);
    const sources = Promise.all([api.documents("personal"), api.documents("department"), api.documents("organization")])
      .then(views => [...new Map(views.flat().map(item => [item.id, item])).values()]);
    Promise.allSettled([sources, api.intelligence(), api.relationships(), api.organization(), api.adaptiveDashboard()] as const)
      .then(([docs, findings, rel, org, adaptive]) => {
        if (!live) return;
        setSnapshot({
          sources: docs.status === "fulfilled" ? docs.value : undefined,
          findings: findings.status === "fulfilled" ? findings.value : undefined,
          relationships: rel.status === "fulfilled" ? rel.value : undefined,
          organization: org.status === "fulfilled" ? org.value : undefined,
          benchmark: adaptive.status === "fulfilled" ? adaptive.value.benchmark ?? undefined : undefined,
          failures: [docs, findings, rel, org, adaptive].filter(result => result.status === "rejected").length,
        });
        setLoading(false);
      });
    return () => { live = false; };
  }, [profile, revision, refresh]);

  const counts = new Map<string, number>();
  snapshot?.organization?.departments.forEach(dept => counts.set(dept.name, 0));
  snapshot?.sources?.forEach(doc => counts.set(doc.team, (counts.get(doc.team) ?? 0) + 1));
  const departmentRows = [...counts].sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...counts.values());
  const decisions = snapshot?.sources?.filter(doc => doc.doc_type === "decision" || doc.doc_type === "proposal")
    .sort((a, b) => (b.doc_date ?? "").localeCompare(a.doc_date ?? "")).slice(0, 4);
  const findings = snapshot?.findings?.slice(0, 4);
  const relations = snapshot?.relationships?.edges ?? [];
  const benchmark = snapshot?.benchmark && Object.values(snapshot.benchmark.arms)[0];
  const latestCheck = checks[0];
  return <div className="overview view">
    <section className="overview-hero" aria-labelledby="overview-title">
      <div className="hero-main">
        <p className="eyebrow"><span className="signal-dot" /> ORGANIZATIONAL INTELLIGENCE</p>
        <h1 id="overview-title">Organization overview</h1>
        <p className="lede">Review what your teams know, where decisions overlap, and which evidence needs a closer look.</p>
        <div className="heading-actions"><button className="primary" onClick={() => navigate("Workspace")}>Open workspace <ArrowRight size={16} aria-hidden="true" /></button>
          <button className="secondary" onClick={() => navigate("Memory")}>Browse memory</button></div>
      </div>
      <div className="hero-context">
        <span className="hero-icon"><GitFork size={24} aria-hidden="true" /></span>
        <div><strong>{profile?.organization_name.split(" · ")[0] ?? "ECHO"}</strong><small>{profile?.department_name ?? "Organizational memory"}</small></div>
        {profile && <button className="icon-button" aria-label="Refresh overview" title="Refresh overview" disabled={loading} onClick={() => setRefresh(v => v + 1)}>
          <RefreshCw size={16} aria-hidden="true" /></button>}
      </div>
    </section>
    {loading && <Loading label="Loading authorized overview…" />}
    {!!snapshot?.failures && <p className="error inline-message" role="alert">Some overview data could not load. Available sections are shown below.</p>}
    <div className="overview-kpis">
      {[
        { name: "Source documents", value: snapshot?.sources?.length, detail: "Visible to this account", icon: FileText },
        { name: "Intelligence findings", value: snapshot?.findings?.length, detail: "Authorized alert feed", icon: Radio },
        { name: "Decision links", value: snapshot?.relationships?.edges.length, detail: "Returned by Memory", icon: GitFork },
        { name: "Guard checks", value: checks.length, detail: "This browser session", icon: Activity },
      ].map(({ name, value, detail, icon: Icon }) => <article className="kpi" key={name}>
        <div><span>{name}</span><Icon size={16} aria-hidden="true" /></div><strong>{value ?? "—"}</strong><small>{detail}</small>
      </article>)}
    </div>
    <div className="overview-grid">
      <section className="surface dashboard-panel">
        <div className="section-heading"><div><h2>Recent intelligence</h2><p>Findings returned for this identity</p></div>
          <button className="text-button" onClick={() => navigate("Intelligence")}>View feed <ArrowRight size={15} aria-hidden="true" /></button></div>
        {findings?.length ? <ul className="dashboard-list">{findings.map(item => <li key={item.id}>
          <div><Mechanism kind={item.mechanism} /><h3>{item.title}</h3><small>{[item.source_department, formatDate(item.created_at)].filter(Boolean).join(" · ")}</small></div>
        </li>)}</ul> : !loading && <Empty title={findings ? "No visible findings" : "Findings unavailable"} />}
      </section>
      <section className="surface dashboard-panel">
        <div className="section-heading"><div><h2>Department activity</h2><p>Visible source documents by department</p></div></div>
        {snapshot?.sources && departmentRows.length ? <ul className="department-bars">{departmentRows.map(([name, count]) => <li key={name}>
          <span>{name}</span><strong>{count}</strong><meter aria-label={`${name} visible documents`} min={0} max={max} value={count} />
        </li>)}</ul> : !loading && <Empty title="No department source counts available" />}
      </section>
      <section className="surface dashboard-panel">
        <div className="section-heading"><div><h2>Decisions and relationships</h2><p>Recent visible records and documented links</p></div>
          <button className="text-button" onClick={() => navigate("Memory")}>Open memory <ArrowRight size={15} aria-hidden="true" /></button></div>
        {!!decisions?.length && <ul className="dashboard-list compact">{decisions.map(doc => <li key={doc.id}>
          <div><h3>{doc.title}</h3><small>{doc.doc_type} · {doc.team} · {formatDate(doc.doc_date)}</small></div>
        </li>)}</ul>}
        {!!relations.length && <ul className="dashboard-list compact">{relations.slice(0, 2).map(edge => <li key={edge.source + edge.target + edge.citation.locator}>
          <GitFork size={16} aria-hidden="true" /><div><h3>{edge.source_label} → {edge.target_label}</h3><small>{edge.citation.title}</small></div>
        </li>)}</ul>}
        {!decisions?.length && !relations.length && !loading && <Empty title="No visible decisions or links" />}
      </section>
      <section className="surface dashboard-panel">
        <div className="section-heading"><div><h2>Guard & evaluation</h2><p>Session activity and benchmark results</p></div></div>
        <div className="overview-result"><div><small>Latest Guard check · this session</small>{latestCheck ? <p>{latestCheck.summary}</p> : <p>No proposals checked yet.</p>}</div>
          {latestCheck && <StatusPill verdict={latestCheck.verdict} />}</div>
        <div className="overview-result"><div><small>Deterministic Replay · current session</small><p>{replay ? `${replay.total} scenarios · ${percent(replay.f1)} warning F1` : "Run Replay to load the deterministic benchmark."}</p></div>
          <button className="text-button" onClick={() => navigate("Replay")}>Replay <ArrowRight size={14} aria-hidden="true" /></button></div>
        <div className="overview-result"><div><small>Recorded · experimental</small><p>{benchmark ? `${snapshot?.benchmark?.cases} cases · ${percent(benchmark.critical_evidence.f1)} evidence F1` : "No independent result available."}</p></div>
          <button className="text-button" onClick={() => navigate("Adaptive Intelligence")}>Evaluation <ArrowRight size={14} aria-hidden="true" /></button></div>
      </section>
    </div>
    {children}
  </div>;
}
