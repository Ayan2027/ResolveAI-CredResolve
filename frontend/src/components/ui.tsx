import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Loader2 } from "lucide-react";
import { api, CATEGORY_LABELS, STATUS_LABELS } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function useApi<T = any>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try { setData(await api<T>(path)); setError(null); } catch (e: any) { setError(e.message); } finally { setLoading(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { reload(); }, [reload]);
  return { data, error, loading, reload, setData };
}

const STATUS_STYLE: Record<string, string> = {
  open: "bg-slate-100 text-slate-700 ring-slate-200", waiting_for_information: "bg-amber-50 text-amber-800 ring-amber-200",
  under_investigation: "bg-sky-50 text-sky-800 ring-sky-200", waiting_for_approval: "bg-violet-50 text-violet-800 ring-violet-200",
  in_progress: "bg-blue-50 text-blue-800 ring-blue-200", testing: "bg-cyan-50 text-cyan-800 ring-cyan-200",
  resolved: "bg-emerald-50 text-emerald-800 ring-emerald-200", escalated: "bg-red-50 text-red-800 ring-red-200",
  closed: "bg-slate-100 text-slate-500 ring-slate-200",
};
const CATEGORY_STYLE: Record<string, string> = {
  bug: "bg-red-50 text-red-700 ring-red-200", new_feature: "bg-indigo-50 text-indigo-700 ring-indigo-200",
  enhancement: "bg-blue-50 text-blue-700 ring-blue-200", config_operational: "bg-amber-50 text-amber-800 ring-amber-200",
  duplicate: "bg-slate-100 text-slate-700 ring-slate-200",
};
const GENERIC: Record<string, string> = {
  pending: "bg-amber-50 text-amber-800 ring-amber-200", approved: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  rejected: "bg-red-50 text-red-700 ring-red-200", agreed: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  proposed: "bg-slate-100 text-slate-700 ring-slate-200", conflicting: "bg-red-50 text-red-700 ring-red-200",
  superseded: "bg-slate-100 text-slate-500 ring-slate-200", current: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  outdated: "bg-red-50 text-red-700 ring-red-200", draft: "bg-amber-50 text-amber-800 ring-amber-200",
  unapproved: "bg-amber-50 text-amber-800 ring-amber-200", conflicting_kb: "bg-red-50 text-red-700 ring-red-200",
  verified: "bg-emerald-50 text-emerald-800 ring-emerald-200", escalated: "bg-red-50 text-red-800 ring-red-200",
  awaiting_approval: "bg-violet-50 text-violet-800 ring-violet-200", testing: "bg-cyan-50 text-cyan-800 ring-cyan-200",
  concluded: "bg-emerald-50 text-emerald-800 ring-emerald-200", running: "bg-sky-50 text-sky-800 ring-sky-200",
  passed: "bg-emerald-50 text-emerald-800 ring-emerald-200", failed: "bg-red-50 text-red-700 ring-red-200",
  refuted: "bg-red-50 text-red-700 ring-red-200", confirmed: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  needs_decision: "bg-amber-50 text-amber-800 ring-amber-200", partially_confirmed: "bg-amber-50 text-amber-800 ring-amber-200",
  selected: "bg-violet-50 text-violet-800 ring-violet-200", candidate: "bg-slate-100 text-slate-700 ring-slate-200",
  todo: "bg-slate-100 text-slate-700 ring-slate-200", in_progress: "bg-blue-50 text-blue-800 ring-blue-200",
  blocked: "bg-red-50 text-red-700 ring-red-200", done: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  open: "bg-amber-50 text-amber-800 ring-amber-200", resolved: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  in_review: "bg-violet-50 text-violet-800 ring-violet-200", changes_requested: "bg-amber-50 text-amber-800 ring-amber-200",
  awaiting_review: "bg-violet-50 text-violet-800 ring-violet-200",
};

export function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap ${tone || "bg-slate-100 text-slate-700 ring-slate-200"}`}>{children}</span>;
}
export const StatusBadge = ({ status }: { status: string }) => <Badge tone={STATUS_STYLE[status]}>{STATUS_LABELS[status] || status}</Badge>;
export const CategoryBadge = ({ category }: { category: string | null }) =>
  category ? <Badge tone={CATEGORY_STYLE[category]}>{CATEGORY_LABELS[category] || category}</Badge> : <Badge>Unclassified</Badge>;
export const StateBadge = ({ value }: { value: string }) => <Badge tone={GENERIC[value]}>{value.replace(/_/g, " ")}</Badge>;

export function Confidence({ value }: { value: number | null | undefined }) {
  if (value == null) return null;
  const pct = Math.round(value * 100);
  const color = pct >= 80 ? "bg-emerald-500" : pct >= 55 ? "bg-amber-500" : "bg-red-400";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-slate-600" title="Confidence">
      <span className="h-1.5 w-14 rounded-full bg-slate-200"><span className={`block h-1.5 rounded-full ${color}`} style={{ width: `${pct}%` }} /></span>{pct}%
    </span>
  );
}

export function Card({ title, actions, children, className = "" }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div><h1 className="text-xl font-semibold text-slate-900">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  );
}

export const Spinner = ({ label = "Loading…" }: { label?: string }) =>
  <div className="flex items-center gap-2 p-6 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;

export const ErrorBox = ({ error }: { error: string | null }) => error
  ? <div className="mb-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{error}</div>
  : null;

export const Empty = ({ children }: { children: ReactNode }) => <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">{children}</div>;

export function timeAgo(iso?: string | null): string {
  if (!iso) return "–";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return `${Math.floor(diff / 86400)} d ago`;
}
export const fmtDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : "–");

function inline(text: string, key: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={`${key}-${i}`} className="font-semibold text-slate-900">{p.slice(2, -2)}</strong>;
    if (p.startsWith("`") && p.endsWith("`")) return <code key={`${key}-${i}`} className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[0.8em]">{p.slice(1, -1)}</code>;
    return <span key={`${key}-${i}`}>{p}</span>;
  });
}

/** Minimal, safe markdown renderer (no HTML injection): headings, lists, bold, code, fenced blocks. */
export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const out: ReactNode[] = [];
  let list: ReactNode[] = [];
  let code: string[] | null = null;
  let lang = "";
  const flush = () => { if (list.length) { out.push(<ul key={`ul${out.length}`} className="my-1 list-disc space-y-1 pl-5">{list}</ul>); list = []; } };
  lines.forEach((line, i) => {
    if (line.startsWith("```")) {
      if (code) { out.push(lang === "diff" ? <DiffView key={`c${i}`} diff={code.join("\n")} /> : <pre key={`c${i}`} className="my-2 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{code.join("\n")}</pre>); code = null; }
      else { flush(); code = []; lang = line.slice(3).trim(); }
      return;
    }
    if (code) { code.push(line); return; }
    if (/^\s*-\s+/.test(line)) { list.push(<li key={`l${i}`}>{inline(line.replace(/^\s*-\s+/, ""), `l${i}`)}</li>); return; }
    flush();
    if (line.startsWith("### ")) out.push(<h4 key={i} className="mt-3 text-sm font-semibold text-slate-900">{inline(line.slice(4), `h${i}`)}</h4>);
    else if (line.startsWith("## ")) out.push(<h3 key={i} className="mt-3 text-base font-semibold text-slate-900">{inline(line.slice(3), `h${i}`)}</h3>);
    else if (line.trim() === "") out.push(<div key={i} className="h-2" />);
    else out.push(<p key={i} className="leading-relaxed">{inline(line, `p${i}`)}</p>);
  });
  flush();
  return <div className="space-y-0.5 text-sm text-slate-700">{out}</div>;
}

export function DiffView({ diff }: { diff: string }) {
  if (!diff) return <Empty>No diff</Empty>;
  return (
    <pre className="my-2 overflow-x-auto rounded-lg border border-slate-200 bg-slate-950 p-3 text-xs leading-5">
      {diff.split("\n").map((l, i) => (
        <div key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "bg-emerald-900/40 text-emerald-200" : l.startsWith("-") && !l.startsWith("---") ? "bg-red-900/40 text-red-200" : l.startsWith("@@") ? "text-sky-300" : "text-slate-300"}>{l || " "}</div>
      ))}
    </pre>
  );
}

export function RequestLink({ r }: { r: { id: number; key: string; title?: string } }) {
  return <Link to={`/requests/${r.id}`} className="font-medium text-brand-700 hover:underline">{r.key}{r.title ? ` · ${r.title}` : ""}</Link>;
}

export function Stat({ label, value, hint, tone = "text-slate-900" }: { label: string; value: ReactNode; hint?: string; tone?: string }) {
  return (
    <div className="card p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${tone}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}
