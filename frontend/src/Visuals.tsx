import { ArrowRight, ChevronDown, FileText, GitFork, Network } from "lucide-react";
import { useState } from "react";
import { Empty, formatDate, mechanisms } from "./Design";
import type { Citation, IntelligenceItem, MemoryDocument, MemoryRelationships } from "./types";

export type MechanismKind = IntelligenceItem["mechanism"];

export function Evidence({ citations, expanded = false }: { citations: Citation[]; expanded?: boolean }) {
  if (!citations.length) return null;
  return <div className="evidence-stack">
    {citations.map(citation => <details key={`${citation.document_id}-${citation.locator}`} className="evidence" open={expanded || undefined}>
      <summary><FileText size={15} aria-hidden="true" /><span className="evidence-title">{citation.title}</span>
        <span className="evidence-label">Evidence</span><ChevronDown size={14} aria-hidden="true" /></summary>
      <blockquote>“{citation.quote}”</blockquote>
      <small>{[citation.department, citation.locator].filter(Boolean).join(" · ")}</small>
    </details>)}
  </div>;
}

export function MechanismSpectrum({ findings, active, onSelect }: {
  findings?: IntelligenceItem[]; active?: MechanismKind | "All"; onSelect: (kind: MechanismKind) => void;
}) {
  const kinds = Object.keys(mechanisms) as MechanismKind[];
  const count = (kind: MechanismKind) => findings?.filter(item => item.mechanism === kind).length;
  return <div className="signal-spectrum">
    {!!findings?.length && <div className="signal-distribution" aria-hidden="true">
      {kinds.map(kind => <span className={`tone-${kind.toLowerCase()}`} key={kind}
        style={{ flexGrow: count(kind) ?? 0 }} hidden={!count(kind)} />)}
    </div>}
    <div className="signal-tiles" role="group" aria-label="Intelligence mechanisms">
      {kinds.map(kind => {
        const { icon: Icon, label } = mechanisms[kind];
        const total = count(kind);
        return <button type="button" className={`signal-tile tone-${kind.toLowerCase()}`} key={kind}
          aria-label={label} title={total == null ? label : `${label} · ${total} visible`}
          aria-pressed={active == null ? undefined : active === kind} onClick={() => onSelect(kind)}>
          <span className="signal-icon"><Icon size={17} aria-hidden="true" /></span><strong>{total ?? "—"}</strong><span>{label}</span>
        </button>;
      })}
    </div>
  </div>;
}

export function RelationshipMap({ data }: { data: MemoryRelationships }) {
  const [pathIndex, setPathIndex] = useState(0);
  const [edgeIndex, setEdgeIndex] = useState(0);
  const paths = data.butterfly_paths.filter(path => path.length > 1);
  const remaining = data.edges.filter(edge => !paths.some(path =>
    path.some((node, index) => node === edge.source_label && path[index + 1] === edge.target_label)));
  const options = [...paths, ...remaining.map(edge => [edge.source_label, edge.target_label])];
  const path = options[pathIndex] ?? options[0];
  if (!data.edges.length || !path?.length) return <Empty title="No documented links">Relationships appear here when accessible sources document a dependency.</Empty>;
  const pair = Math.min(edgeIndex, path.length - 2);
  const evidence = data.edges.filter(edge => edge.source_label === path[pair] && edge.target_label === path[pair + 1]);
  return <div className="relation-map">
    <div className="map-toolbar">
      <span><GitFork size={15} aria-hidden="true" /> {data.edges.length} documented {data.edges.length === 1 ? "link" : "links"}</span>
      {options.length > 1 && <label>Path <select aria-label="Dependency path" value={options[pathIndex] ? pathIndex : 0} onChange={event => {
        setPathIndex(Number(event.target.value));
        setEdgeIndex(0);
      }}>
        {options.map((nodes, index) => <option key={index} value={index}>
          {nodes[0]} → {nodes.at(-1)}
        </option>)}
      </select></label>}
    </div>
    <ol className="relation-track" aria-label="Nodes in dependency order">
      {path.map((node, index) => <li key={`${node}-${index}`}>
        {index > 0 && <ArrowRight className={index - 1 === pair ? "map-arrow current" : "map-arrow"} size={16} aria-hidden="true" />}
        <button type="button" className="map-node" aria-pressed={index === pair || index === pair + 1}
          aria-label={`Inspect dependency at ${node}`} onClick={() => setEdgeIndex(index === 0 ? 0 : index - 1)}>
          <Network size={15} aria-hidden="true" /><span>{node}</span>
        </button>
      </li>)}
    </ol>
    {evidence.length > 0 && <div className="map-inspector">
      <p><strong>{path[pair]}</strong><ArrowRight size={13} aria-hidden="true" /><strong>{path[pair + 1]}</strong></p>
      <Evidence citations={[...new Map(evidence.map(edge => [`${edge.citation.document_id}:${edge.citation.locator}`, edge.citation])).values()]} />
    </div>}
  </div>;
}

export function DecisionTimeline({ documents, limit }: { documents: MemoryDocument[]; limit?: number }) {
  const decisions = documents.filter(doc => (doc.doc_type === "decision" || doc.doc_type === "proposal") && doc.doc_date)
    .sort((a, b) => Date.parse(b.doc_date!) - Date.parse(a.doc_date!)).slice(0, limit);
  if (!decisions.length) return <Empty title="No dated decisions or proposals" />;
  return <ol className="decision-history">{decisions.map(doc => <li key={doc.id}>
    <i aria-hidden="true" /><div><time dateTime={doc.doc_date}>{formatDate(doc.doc_date)}</time>
      <strong>{doc.title}</strong><small>{doc.team} · {doc.doc_type}</small></div>
  </li>)}</ol>;
}

export function FeedbackFlow({ pending, approved, rejected, shareable }: {
  pending: number; approved: number; rejected: number; shareable: number;
}) {
  const stages = [
    { label: "Awaiting review", value: pending },
    { label: "Reviewed", value: approved + rejected, detail: `${approved} approved · ${rejected} rejected` },
    { label: "Shareable candidates", value: shareable },
  ];
  return <ol className="feedback-flow">{stages.map((stage, index) => <li key={stage.label}>
    {index > 0 && <ArrowRight size={17} aria-hidden="true" />}
    <div><span>{stage.label}</span><strong>{stage.value}</strong>{stage.detail && <small>{stage.detail}</small>}</div>
  </li>)}</ol>;
}
