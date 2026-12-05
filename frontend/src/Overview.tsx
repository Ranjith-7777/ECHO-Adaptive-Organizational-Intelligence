import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Activity, ArrowRight, FileText, GitFork, Layers3, MessageSquare, Radio, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "./api";
import { Empty, Loading, Mechanism, StatusPill, formatDate, percent } from "./Design";
import { MechanismSpectrum, RelationshipMap } from "./Visuals";
import type { MechanismKind } from "./Visuals";
import type { Evaluation, MemoryDocument, Profile, ReplayMetrics } from "./types";

interface Snapshot {
  sources?: MemoryDocument[];
  findings?: Awaited<ReturnType<typeof api.intelligence>>;
  relationships?: Awaited<ReturnType<typeof api.relationships>>;
  organization?: Awaited<ReturnType<typeof api.organization>>;
  benchmark?: NonNullable<Awaited<ReturnType<typeof api.adaptiveDashboard>>["benchmark"]>;
  failures: number;
}

export function Overview({ profile, revision, checks, replay, navigate, openMechanism, children }: {
  profile?: Profile; revision: number; checks: Evaluation[]; replay: ReplayMetrics | null;
  navigate: (tab: "Workspace" | "Memory" | "Ask ECHO" | "Intelligence" | "Replay" | "Adaptive Intelligence") => void;
  openMechanism: (kind: MechanismKind) => void;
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
  const events = [
    ...(snapshot?.sources ?? []).filter(doc => doc.uploaded_at).map(doc => ({
      id: `doc-${doc.id}`, title: doc.title, department: doc.team, date: doc.uploaded_at,
      action: () => navigate("Memory"), mechanism: undefined,
    })),
    ...(snapshot?.findings ?? []).filter(item => item.created_at).map(item => ({
      id: `signal-${item.id}`, title: item.title, department: item.source_department, date: item.created_at,
      action: () => openMechanism(item.mechanism), mechanism: item.mechanism,
    })),
  ].sort((a, b) => (b.date ?? "").localeCompare(a.date ?? "")).slice(0, 5);
  const benchmark = snapshot?.benchmark && Object.values(snapshot.benchmark.arms)[0];
  const latestCheck = checks[0];
  return <div className="overview view">
    <section className="briefing-head" aria-labelledby="overview-title">
      <div>
        <p className="briefing-context"><span className="signal-dot" />{profile?.department_name ?? "Workspace"}</p>
        <h1 id="overview-title">Organization overview</h1>
        <p className="briefing-person">{profile?.display_name ? `Signed in as ${profile.display_name}` : "Explore the knowledge you can access."}</p>
      </div>
      <div className="heading-actions">
        <button className="primary" onClick={() => navigate("Workspace")}><ShieldCheck size={16} aria-hidden="true" />Check a proposal</button>
        <button className="secondary" onClick={() => navigate("Ask ECHO")}><MessageSquare size={16} aria-hidden="true" />Ask ECHO</button>
        {profile && <button className="icon-button refresh-view" aria-label="Refresh overview" title="Refresh overview" disabled={loading}
          onClick={() => setRefresh(value => value + 1)}><RefreshCw size={16} aria-hidden="true" /></button>}
      </div>
    </section>
    {!!snapshot?.failures && <p className="error" role="alert">Some workspace data could not load.</p>}
    <div className="overview-kpis" aria-busy={loading}>
      {[
        { name: "Sources", value: snapshot?.sources?.length, detail: "Visible documents", icon: FileText, tone: "blue" },
        { name: "Findings", value: snapshot?.findings?.length, detail: "Visible intelligence", icon: Radio, tone: "accent" },
        { name: "Dependencies", value: snapshot?.relationships?.edges.length, detail: "Documented decision links", icon: GitFork, tone: "green" },
        { name: "Guard checks", value: checks.length, detail: "This browser session", icon: Activity, tone: "warning" },
      ].map(({ name, value, detail, icon: Icon, tone }) => <article className={`kpi kpi-${tone}`} key={name}>
        <div><span className="kpi-icon"><Icon size={16} aria-hidden="true" /></span><span>{name}</span></div>
        {value == null && loading ? <span className="kpi-skeleton skeleton" aria-hidden="true" /> : <strong>{value ?? "—"}</strong>}
        <small>{detail}</small>
      </article>)}
    </div>
    <div className="briefing-grid">
      <section className="surface dashboard-panel map-panel">
        <div className="section-heading"><div><h2>Memory map</h2><p>Trace a decision back to its source.</p></div>
          <button className="text-button" onClick={() => navigate("Memory")}>Open Memory <ArrowRight size={14} aria-hidden="true" /></button></div>
        {snapshot?.relationships ? <RelationshipMap data={snapshot.relationships} /> : loading
          ? <Loading label="Loading relationships…" /> : <Empty title="Relationships unavailable" />}
      </section>
      <section className="surface dashboard-panel knowledge-panel">
        <div className="section-heading"><div><h2>Department knowledge</h2><p>Visible documents by department</p></div><Layers3 size={18} aria-hidden="true" /></div>
        {snapshot?.sources?.length && departmentRows.length ? <ul className="department-bars">
          {departmentRows.map(([name, count]) => <li key={name} className={name === profile?.department_name ? "current-department" : ""}>
            <span>{name}</span><strong>{count}</strong><meter aria-label={`${name} visible documents`} min={0} max={max} value={count} />
          </li>)}
        </ul> : loading ? <Loading label="Loading department counts…" /> : <Empty title={snapshot?.sources ? "No visible sources yet" : "Department counts unavailable"} />}
      </section>
      <section className="surface dashboard-panel signals-panel">
        <div className="section-heading"><div><h2>Intelligence signals</h2><p>Open a mechanism to inspect its findings.</p></div>
          <button className="text-button" onClick={() => navigate("Intelligence")}>View feed <ArrowRight size={14} aria-hidden="true" /></button></div>
        <MechanismSpectrum findings={snapshot?.findings} onSelect={openMechanism} />
      </section>
      <section className="surface dashboard-panel activity-panel">
        <div className="section-heading"><div><h2>Recent activity</h2><p>Visible uploads and findings</p></div><Activity size={18} aria-hidden="true" /></div>
        {events.length ? <ul className="activity-feed">{events.map(event => <li key={event.id}>
          <button type="button" onClick={event.action}>
            <span className="activity-icon">{event.mechanism ? <Radio size={15} aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />}</span>
            <span><strong>{event.title}</strong><small>{[event.department, formatDate(event.date)].filter(Boolean).join(" · ")}</small></span>
            {event.mechanism && <Mechanism kind={event.mechanism} />}
          </button>
        </li>)}</ul> : loading ? <Loading label="Loading workspace activity…" /> : <Empty title="No recent visible activity" />}
      </section>
      <section className="surface dashboard-panel evaluations-panel">
        <div className="section-heading"><h2>Checks and benchmarks</h2><ShieldCheck size={18} aria-hidden="true" /></div>
        <div className="overview-result"><div><small>Latest Guard check · this session</small><p>{latestCheck?.summary ?? "No proposals checked yet."}</p></div>
          {latestCheck && <StatusPill verdict={latestCheck.verdict} />}</div>
        <div className="overview-result"><div><small>Deterministic Replay · current session</small><p>{replay ? `${replay.total} cases · ${percent(replay.f1)} warning F1` : "No replay run yet."}</p></div>
          <button className="text-button" onClick={() => navigate("Replay")}>Replay <ArrowRight size={14} aria-hidden="true" /></button></div>
        <div className="overview-result"><div><small>Recorded independent evaluation</small><p>{benchmark ? `${snapshot?.benchmark?.cases} cases · ${percent(benchmark.critical_evidence.f1)} evidence F1` : "No result available."}</p></div>
          <button className="text-button" onClick={() => navigate("Adaptive Intelligence")}>Evaluation <ArrowRight size={14} aria-hidden="true" /></button></div>
      </section>
    </div>
    {children}
  </div>;
}
