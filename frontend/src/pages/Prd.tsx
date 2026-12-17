import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, Edit3, Save, Send, UserPlus } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ApprovalItem } from "../components/Approvals";
import { Badge, Card, Empty, ErrorBox, fmtDate, PageHeader, Spinner, StateBadge, timeAgo, useApi } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

const ORDER: [string, string][] = [
  ["problem_statement", "Problem statement"], ["target_users", "Target users"], ["current_workflow", "Current workflow"],
  ["pain_points", "Pain points"], ["business_impact", "Business impact"], ["goals", "Goals and non-goals"],
  ["assumptions_challenged", "Assumptions challenged"], ["proposed_solution", "Proposed solution"], ["alternatives", "Alternatives considered"],
  ["existing_capabilities", "Existing capabilities and dependencies"], ["edge_cases", "Edge cases"], ["acceptance_criteria", "Acceptance criteria"],
  ["success_metrics", "Success metrics"], ["open_questions", "Open questions"], ["rollout", "Rollout plan"],
];

function renderValue(v: any): JSX.Element {
  if (v == null || v === "") return <span className="text-slate-400">–</span>;
  if (typeof v === "string") return <p className="whitespace-pre-wrap text-sm text-slate-700">{v}</p>;
  if (Array.isArray(v)) {
    if (v.length && typeof v[0] === "object") {
      const keys = Object.keys(v[0]);
      return (
        <div className="overflow-x-auto"><table className="w-full"><thead><tr>{keys.map((k) => <th key={k} className="th">{k.replace(/_/g, " ")}</th>)}</tr></thead>
          <tbody>{v.map((row, i) => <tr key={i} className="border-t border-slate-100">{keys.map((k) => <td key={k} className="td">{typeof row[k] === "boolean" ? (row[k] ? "yes" : "no") : String(row[k] ?? "")}</td>)}</tr>)}</tbody></table></div>
      );
    }
    return <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{v.map((x, i) => <li key={i}>{String(x)}</li>)}</ul>;
  }
  return <div className="space-y-2">{Object.entries(v).map(([k, x]) => <div key={k}><div className="text-xs font-semibold uppercase text-slate-500">{k.replace(/_/g, " ")}</div>{renderValue(x)}</div>)}</div>;
}

const toEditable = (v: any) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));
const fromEditable = (orig: any, text: string) => (typeof orig === "string" ? text : JSON.parse(text));

export default function Prd() {
  const { id } = useParams();
  const { user } = useAuth();
  const { data: p, error, reload, setData } = useApi<any>(`/api/prds/${id}`, [id]);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [stmt, setStmt] = useState("");
  const [sName, setSName] = useState("");
  const [sRole, setSRole] = useState("");
  const [version, setVersion] = useState<number | null>(null);
  const [resolveNote, setResolveNote] = useState("");
  const [merged, setMerged] = useState("");

  async function call(path: string, body: unknown, method?: string) {
    setErr(null);
    try { const out = await api<any>(path, { body, method }); if (out?.sections) setData(out); else await reload(); return out; }
    catch (e) { setErr((e as Error).message); return null; }
  }

  if (error) return <ErrorBox error={error} />;
  if (!p) return <Spinner />;
  const sections = version ? p.versions.find((v: any) => v.version === version)?.sections : p.sections;
  const openConflicts = p.conflicts.filter((c: any) => c.status === "open");
  const pendingAppr = p.approvals.filter((a: any) => a.status === "pending");

  return (
    <div>
      <PageHeader title={p.title}
        subtitle={<span className="flex flex-wrap items-center gap-2"><StateBadge value={p.status} /><span>v{p.current_version}{p.approved_version ? ` · approved version v${p.approved_version}` : ""}</span>
          {p.request && <Link to={`/requests/${p.request.id}`} className="text-brand-700">{p.request.key}</Link>}<span>updated {timeAgo(p.updated_at)}</span></span>}
        actions={<>
          <select className="input w-auto" value={version ?? ""} onChange={(e) => setVersion(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Current version (v{p.current_version})</option>
            {p.versions.map((v: any) => <option key={v.version} value={v.version}>v{v.version} – {v.author}</option>)}
          </select>
          {p.status !== "approved" && pendingAppr.length === 0 && openConflicts.length === 0 && <button className="btn-primary" onClick={() => call(`/api/prds/${p.id}/submit`, {})}><Send className="h-4 w-4" />Request approval</button>}
        </>} />
      <ErrorBox error={err} />
      {openConflicts.length > 0 && (
        <div className="mb-6 rounded-xl border border-red-200 bg-red-50 p-4">
          <div className="flex items-center gap-2 font-semibold text-red-800"><AlertTriangle className="h-4 w-4" />{openConflicts.length} unresolved requirement conflict(s). Agreed requirements stay in force until an authorised decision.</div>
          {openConflicts.map((c: any) => (
            <div key={c.id} className="mt-3 rounded-lg bg-white p-3 text-sm">
              <div className="font-semibold text-slate-900">{c.aspect}</div>
              <div className="mt-2 grid gap-3 md:grid-cols-2">
                {[c.existing, c.new].map((r: any) => (
                  <div key={r.key} className="rounded-lg border border-slate-200 p-2">
                    <div className="flex items-center gap-2"><span className="font-mono text-xs">{r.key}</span><StateBadge value={r.status} /></div>
                    <p className="mt-1">“{r.statement}”</p><p className="mt-1 text-xs text-slate-500">{r.stakeholder_name} · {r.stakeholder_role}</p>
                  </div>))}
              </div>
              <p className="mt-2 text-slate-600">What conflicts: {c.description}</p>
              <div className="mt-3 space-y-2">
                <input className="input" placeholder="Rationale for the decision (required)" value={resolveNote} onChange={(e) => setResolveNote(e.target.value)} />
                <input className="input" placeholder="Merged wording (only for merge)" value={merged} onChange={(e) => setMerged(e.target.value)} />
                <div className="flex flex-wrap gap-2">
                  <button className="btn-secondary" disabled={resolveNote.length < 3} onClick={() => call(`/api/conflicts/${c.id}/resolve`, { decision: "keep_existing", note: resolveNote })}>Keep {c.existing.key}</button>
                  <button className="btn-secondary" disabled={resolveNote.length < 3} onClick={() => call(`/api/conflicts/${c.id}/resolve`, { decision: "accept_new", note: resolveNote })}>Accept {c.new.key}</button>
                  <button className="btn-primary" disabled={resolveNote.length < 3 || merged.length < 5} onClick={() => call(`/api/conflicts/${c.id}/resolve`, { decision: "merge", note: resolveNote, merged_statement: merged })}>Approve merged wording</button>
                </div>
                <p className="text-xs text-slate-500">Only an Admin or the PRD owner can decide. Your role: {user?.role}.</p>
              </div>
            </div>))}
        </div>
      )}
      {pendingAppr.length > 0 && <Card title="Stakeholder approval" className="mb-6"><div className="space-y-3">{pendingAppr.map((a: any) => <ApprovalItem key={a.id} a={a} onDone={reload} />)}</div></Card>}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          {version && <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Viewing historical version v{version} (read-only).</div>}
          {ORDER.filter(([k]) => sections?.[k] !== undefined).map(([k, label]) => (
            <Card key={k} title={label} actions={!version && editing !== k && <button className="text-xs text-brand-700" onClick={() => { setEditing(k); setDraft(toEditable(p.sections[k])); setNote(""); }}><Edit3 className="inline h-3 w-3" /> Edit</button>}>
              {editing === k ? (
                <div className="space-y-2">
                  <textarea className="input min-h-[160px] font-mono text-xs" value={draft} onChange={(e) => setDraft(e.target.value)} />
                  <input className="input" placeholder="Change note" value={note} onChange={(e) => setNote(e.target.value)} />
                  <div className="flex gap-2">
                    <button className="btn-primary" onClick={async () => {
                      let value;
                      try { value = fromEditable(p.sections[k], draft); } catch { setErr("Invalid JSON for this structured section"); return; }
                      const out = await call(`/api/prds/${p.id}`, { sections: { [k]: value }, note }, "PUT");
                      if (out) setEditing(null);
                    }}><Save className="h-4 w-4" />Save as new version</button>
                    <button className="btn-secondary" onClick={() => setEditing(null)}>Cancel</button>
                  </div>
                  {p.status === "approved" && <p className="text-xs text-amber-700">This PRD is approved. Saving creates v{p.current_version + 1} and requires re-approval; approved v{p.approved_version} stays intact.</p>}
                </div>
              ) : renderValue(sections[k])}
            </Card>
          ))}
        </div>
        <div className="space-y-6">
          <Card title="Requirements">
            <ul className="space-y-2">{p.requirements.map((r: any) => (
              <li key={r.id} className="text-sm"><div className="flex items-center gap-2"><span className="font-mono text-xs">{r.key}</span><StateBadge value={r.status} /></div>
                <p className={r.status === "superseded" || r.status === "rejected" ? "text-slate-400 line-through" : "text-slate-800"}>{r.statement}</p>
                <p className="text-xs text-slate-500">{r.stakeholder_name}{r.stakeholder_role ? ` · ${r.stakeholder_role}` : ""}</p></li>))}</ul>
            <div className="mt-4 space-y-2 border-t border-slate-100 pt-4">
              <div className="label flex items-center gap-1"><UserPlus className="h-3 w-3" />Add stakeholder input</div>
              <textarea className="input" placeholder="Requirement statement" value={stmt} onChange={(e) => setStmt(e.target.value)} />
              <div className="flex gap-2"><input className="input" placeholder="Stakeholder name" value={sName} onChange={(e) => setSName(e.target.value)} /><input className="input" placeholder="Role" value={sRole} onChange={(e) => setSRole(e.target.value)} /></div>
              <button className="btn-secondary w-full justify-center" disabled={stmt.length < 5 || sName.length < 2}
                onClick={async () => { const out = await call(`/api/prds/${p.id}/requirements`, { statement: stmt, stakeholder_name: sName, stakeholder_role: sRole }); if (out) { setStmt(""); await reload(); } }}>Add & check for conflicts</button>
              <button className="text-xs text-brand-700" onClick={() => { setSName(user?.name || ""); setSRole(user?.title || ""); }}>Use my name</button>
            </div>
          </Card>
          <Card title="Resolved conflicts">
            {p.conflicts.filter((c: any) => c.status !== "open").length === 0 ? <p className="text-sm text-slate-500">None.</p> :
              <ul className="space-y-2 text-sm">{p.conflicts.filter((c: any) => c.status !== "open").map((c: any) => (
                <li key={c.id}><strong>{c.aspect}</strong>: {c.resolution?.replace(/_/g, " ")} by {c.resolved_by?.name}<div className="text-xs text-slate-500">{c.resolution_note}</div></li>))}</ul>}
          </Card>
          <Card title="Engineering tasks">
            {p.tasks.length === 0 ? <Empty>Created automatically after approval.</Empty> :
              <ul className="space-y-1 text-sm">{p.tasks.map((t: any) => <li key={t.id} className="flex justify-between gap-2"><span><span className="font-mono text-xs">{t.key}</span> {t.title}</span><Badge>{t.priority}</Badge></li>)}</ul>}
          </Card>
          <Card title="Version history">
            <ul className="space-y-2 text-sm">{[...p.versions].reverse().map((v: any) => (
              <li key={v.version}><button className="font-medium text-brand-700" onClick={() => setVersion(v.version)}>v{v.version}</button> · {v.author} · <span className="text-xs text-slate-500">{fmtDate(v.created_at)}</span><div className="text-xs text-slate-600">{v.change_note}</div></li>))}</ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
