import { Activity, AudioLines, GitFork, Link2, Moon, RotateCcw, ScanEye, Shield, Sun, Waves } from "lucide-react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import type { IntelligenceItem, Verdict } from "./types";

export const mechanisms = {
  ANTIBODY: { label: "Antibody", icon: Shield },
  REWIND: { label: "Rewind", icon: RotateCcw },
  BUTTERFLY: { label: "Butterfly", icon: GitFork },
  BRIDGE: { label: "Bridge", icon: Link2 },
  BLINDSPOT: { label: "Blindspot", icon: ScanEye },
};

const verdictLabels: Record<Verdict, string> = {
  BLOCK: "Block", VERIFY: "Verify first", PREMISE_CHANGED: "Premise changed", CLEAR: "Clear", SILENT: "Quiet",
};

export function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><AudioLines size={22} strokeWidth={2.25} /></span>;
}

export function ThemeButton() {
  const [theme, setTheme] = useState(() => localStorage.getItem("echo-theme") === "light" ? "light" : "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("echo-theme", theme);
    const canvas = getComputedStyle(document.documentElement).getPropertyValue("--canvas").trim();
    if (canvas) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", canvas);
  }, [theme]);
  const label = theme === "dark" ? "Switch to light theme" : "Switch to dark theme";
  return <button type="button" className="icon-button" aria-label={label} title={label}
    onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ?
      <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}</button>;
}

export function Mechanism({ kind }: { kind: IntelligenceItem["mechanism"] }) {
  const { icon: Icon, label } = mechanisms[kind];
  return <span className={`mechanism mechanism-${kind.toLowerCase()}`}><Icon size={14} aria-hidden="true" />{label}</span>;
}

export function StatusPill({ verdict }: { verdict: Verdict }) {
  return <span className={`status status-${verdict.toLowerCase()}`}><i aria-hidden="true" />{verdictLabels[verdict]}</span>;
}

export function PageHeading({ label, title, children, actions }: {
  label: string; title: string; children?: ReactNode; actions?: ReactNode;
}) {
  return <div className="view-heading">
    <div><p className="eyebrow">{label}</p><h1>{title}</h1>{children && <p className="lede">{children}</p>}</div>
    {actions && <div className="heading-actions">{actions}</div>}
  </div>;
}

export function Loading({ label }: { label: string }) {
  return <div className="loading-state" role="status"><Activity size={16} aria-hidden="true" />
    <span>{label}</span><span className="skeleton" aria-hidden="true" /></div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty-state"><Waves size={20} aria-hidden="true" /><strong>{title}</strong>
    {children && <p>{children}</p>}</div>;
}

export const percent = (value?: number | null, digits = 1) => value == null ? "—" : `${(value * 100).toFixed(digits)}%`;
export const formatDate = (value?: string) => value
  ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value)) : "—";
