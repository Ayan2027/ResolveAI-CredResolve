import { useState } from "react";
import { Link } from "react-router-dom";
import { CATEGORY_LABELS, STATUS_LABELS, api, type RequestSummary } from "../api";
import { useAuth } from "../auth";
import { ApprovalItem } from "../components/Approvals";
import { Badge, Card, CategoryBadge, Confidence, Empty, ErrorBox, PageHeader, RequestLink, Spinner, StateBadge, StatusBadge, fmtDate, timeAgo, useApi } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function Workflow() {
  const [view, setView] = useState<"board" | "table">("board");
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [mine, setMine] = useState(false);
  const qs = new URLSearchParams({ ...(category ? { category } : {}), ...(q ? { q } : {}), ...(mine ? { mine: "true" } : {}) }).toString();
  const { data, error } = useApi<RequestSummary[]>(`/api/requests?${qs}`, [qs]);
  const cols = ["open", "waiting_for_information", "under_investigation", "waiting_for_approval", "in_progress", "testing", "resolved", "escalated"];
  return (
    <div>
      <PageHeader title="Workflow & status tracking" subtitle="Every request, its owner, pending actions and blockers."
        actions={<div className="flex rounded-lg border border-slate-300 bg-white p-0.5 text-sm">{(["board", "table"] as const).map((v) => <button key={v} onClick={() => setView(v)} className={`rounded-md px-3 py-1 capitalize ${view === v ? "bg-slate-900 text-white" : "text-slate-600"}`}>{v}</button>)}</div>} />
      <div className="mb-4 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Search key, title, text" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input max-w-xs" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All categories</option>{Object.entries(CATEGORY_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />Mine only</label>
      </div>
      <ErrorBox error={error} />
      {!data ? <Spinner /> : view === "board" ? (
        <div className="grid grid-cols-1 gap-3 pb-4 sm:grid-cols-2 xl:grid-cols-4">
          {cols.map((c) => {
            const items = data.filter((r) => r.status === c || (c === "resolved" && r.status === "closed"));
            return (
              <div key={c} className="min-h-[120px] rounded-xl bg-slate-100 p-2">
                <div className="mb-2 flex items-center justify-between px-1"><span className="text-xs font-semibold uppercase text-slate-600">{STATUS_LABELS[c]}</span><span className="text-xs text-slate-500">{items.length}</span></div>
                <div className="space-y-2">{items.map((r) => (
                  <Link key={r.id} to={`/requests/${r.id}`} className="block rounded-lg bg-white p-3 shadow-sm hover:ring-2 hover:ring-brand-100">
                    <div className="flex items-center justify-between gap-1"><span className="font-mono text-xs text-slate-500">{r.key}</span><CategoryBadge category={r.category} /></div>
                    <div className="mt-1 line-clamp-2 text-sm font-medium text-slate-800">{r.title}</div>
                    <div className="mt-2 text-xs text-slate-500">Owner: {r.owner.name}</div>
                    {r.pending_actions[0] && <div className="mt-1 line-clamp-2 text-xs text-violet-700">→ {r.pending_actions[0]}</div>}
                    {r.blockers.length > 0 && <div className="mt-1 text-xs text-red-700">⚠ {r.blockers.length} blocker(s)</div>}
                    <div className="mt-1 text-[11px] text-slate-400">{timeAgo(r.updated_at)}</div>
                  </Link>))}</div>
              </div>
            );
          })}
        </div>
      ) : (
        <Card>
          {data.length === 0 ? <Empty>No requests.</Empty> : (
            <div className="overflow-x-auto"><table className="w-full">
              <thead><tr className="border-b border-slate-100"><th className="th">Request</th><th className="th">Category</th><th className="th">Status</th><th className="th">Owner</th><th className="th">Pending actions</th><th className="th">Blockers</th><th className="th">Last updated</th></tr></thead>
              <tbody>{data.map((r) => (
                <tr key={r.id} className="border-b border-slate-50">
                  <td className="td"><RequestLink r={r} /></td><td className="td"><CategoryBadge category={r.category} /><div className="mt-1"><Confidence value={r.confidence} /></div></td>
                  <td className="td"><StatusBadge status={r.status} /></td><td className="td">{r.owner.name}</td>
                  <td className="td text-xs">{r.pending_actions.join("; ") || "–"}</td><td className="td text-xs text-red-700">{r.blockers.join("; ") || "–"}</td>
                  <td className="td text-xs text-slate-500">{fmtDate(r.updated_at)}</td>
                </tr>))}</tbody>
            </table></div>
          )}
        </Card>
      )}
    </div>
  );
}

export function Approvals() {
  const [status, setStatus] = useState("pending");
  const { data, error, reload } = useApi<any[]>(`/api/approvals?status=${status}`, [status]);
  return (
    <div>
      <PageHeader title="Approvals" subtitle="Proposed actions waiting for a human. Nothing sensitive executes without one."
        actions={<select className="input w-auto" value={status} onChange={(e) => setStatus(e.target.value)}>{["pending", "approved", "rejected", "all"].map((s) => <option key={s}>{s}</option>)}</select>} />
      <ErrorBox error={error} />
      {!data ? <Spinner /> : data.length === 0 ? <Empty>No {status} approvals.</Empty> : <div className="space-y-3">{data.map((a) => <ApprovalItem key={a.id} a={a} onDone={reload} />)}</div>}
    </div>
  );
}

export function PrdList() {
  const { data, error } = useApi<any[]>("/api/prds");
  return (
    <div>
      <PageHeader title="Product requirement documents" subtitle="Drafted by the agent from conversations; edited and approved by people." />
      <ErrorBox error={error} />
      <Card>{!data ? <Spinner /> : data.length === 0 ? <Empty>No PRDs yet. Describe a product need on the New request page.</Empty> : (
        <table className="w-full"><thead><tr className="border-b border-slate-100"><th className="th">PRD</th><th className="th">Status</th><th className="th">Version</th><th className="th">Request</th><th className="th">Conflicts</th><th className="th">Updated</th></tr></thead>
          <tbody>{data.map((p) => (
            <tr key={p.id} className="border-b border-slate-50"><td className="td"><Link className="font-medium text-brand-700" to={`/prds/${p.id}`}>{p.title}</Link></td>
              <td className="td"><StateBadge value={p.status} /></td><td className="td">v{p.current_version}{p.approved_version ? ` (approved v${p.approved_version})` : ""}</td>
              <td className="td">{p.request ? <Link className="text-brand-700" to={`/requests/${p.request.id}`}>{p.request.key}</Link> : "–"}</td>
              <td className="td">{p.open_conflicts ? <Badge tone="bg-red-50 text-red-700 ring-red-200">{p.open_conflicts} open</Badge> : "–"}</td><td className="td text-xs text-slate-500">{timeAgo(p.updated_at)}</td></tr>))}</tbody></table>
      )}</Card>
    </div>
  );
}

export function Tasks() {
  const { can } = useAuth();
  const { data, error, reload } = useApi<any[]>("/api/tasks");
  const users = useApi<any[]>("/api/admin/users");
  const [err, setErr] = useState<string | null>(null);
  const patch = async (id: number, body: unknown) => { try { await api(`/api/tasks/${id}`, { method: "PATCH", body }); setErr(null); reload(); } catch (e) { setErr((e as Error).message); } };
  return (
    <div>
      <PageHeader title="Engineering tasks" subtitle="Generated from approved PRDs, with priorities, dependencies and acceptance criteria." />
      <ErrorBox error={error || err} />
      {!data ? <Spinner /> : data.length === 0 ? <Empty>No tasks.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-2">{data.map((t) => (
          <div key={t.id} className="card p-4">
            <div className="flex items-start justify-between gap-2">
              <div><span className="font-mono text-xs text-slate-500">{t.key}</span><h3 className="text-sm font-semibold text-slate-900">{t.title}</h3></div>
              <div className="flex items-center gap-1"><Badge>{t.priority}</Badge><StateBadge value={t.status} /></div>
            </div>
            <p className="mt-2 text-sm text-slate-600">{t.description}</p>
            <div className="label mt-3">Acceptance criteria</div>
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-700">{t.acceptance_criteria.map((a: string, i: number) => <li key={i}>{a}</li>)}</ul>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              {t.request && <Link className="text-brand-700" to={`/requests/${t.request.id}`}>{t.request.key}</Link>}
              {t.prd_id && <Link className="text-brand-700" to={`/prds/${t.prd_id}`}>PRD #{t.prd_id}</Link>}
              {t.estimate_days && <span>est. {t.estimate_days} d</span>}{t.depends_on.length > 0 && <span>depends on {t.depends_on.join(", ")}</span>}
            </div>
            {can("task.update") ? (
              <div className="mt-3 flex flex-wrap gap-2">
                <select className="input w-auto" value={t.status} onChange={(e) => patch(t.id, { status: e.target.value })}>{["todo", "in_progress", "blocked", "done"].map((s) => <option key={s}>{s}</option>)}</select>
                <select className="input w-auto" value={t.assignee?.id ?? 0} onChange={(e) => patch(t.id, { assignee_id: Number(e.target.value) })}>
                  <option value={0}>Unassigned</option>{users.data?.filter((u) => u.role !== "business").map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </select>
              </div>
            ) : <p className="mt-3 text-xs text-slate-500">Assignee: {t.assignee?.name || "unassigned"}</p>}
          </div>))}</div>
      )}
    </div>
  );
}

export function Knowledge() {
  const { can, user } = useAuth();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const path = `/api/knowledge?${new URLSearchParams({ ...(search ? { q: search } : {}), ...(kind ? { kind } : {}) })}`;
  const { data, error, reload } = useApi<any[]>(path, [path]);
  const [form, setForm] = useState({ kind: "business_rule", title: "", content: "", rule_key: "", valid_from: "", supersedes_id: "" });
  const [err, setErr] = useState<string | null>(null);
  const kinds = ["business_rule", "resolved_issue", "prd", "product_doc", "decision", "feedback", "misclassification", "escalation", "open_request"];
  async function add() {
    try {
      await api("/api/knowledge", { body: { kind: form.kind, title: form.title, content: form.content, rule_key: form.rule_key || null, valid_from: form.valid_from || null, supersedes_id: form.supersedes_id ? Number(form.supersedes_id) : null } });
      setForm({ ...form, title: "", content: "" }); setErr(null); reload();
    } catch (e) { setErr((e as Error).message); }
  }
  async function setStatus(id: number, status: string) { try { await api(`/api/knowledge/${id}`, { method: "PATCH", body: { status } }); setErr(null); reload(); } catch (e) { setErr((e as Error).message); } }
  return (
    <div>
      <PageHeader title="Knowledge base & memory" subtitle="Historical issues, rules, PRDs, decisions and feedback. Outdated or unapproved knowledge is flagged, never treated as current truth." />
      <ErrorBox error={error || err} />
      <div className="mb-4 flex flex-wrap gap-2">
        <input className="input max-w-md" placeholder="Semantic search, e.g. 'can we call customers in the evening'" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && setSearch(q)} />
        <button className="btn-secondary" onClick={() => setSearch(q)}>Search</button>
        {search && <button className="btn-secondary" onClick={() => { setQ(""); setSearch(""); }}>Clear</button>}
        <select className="input max-w-xs" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All kinds</option>{kinds.map((k) => <option key={k}>{k}</option>)}</select>
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-3 xl:col-span-2">
          {!data ? <Spinner /> : data.length === 0 ? <Empty>No knowledge items match.</Empty> : data.map((k) => (
            <div key={k.id} className={`card p-4 ${k.trust !== "current" ? "border-amber-200" : ""}`}>
              <div className="flex flex-wrap items-center gap-2"><Badge>{k.kind}</Badge><StateBadge value={k.trust === "conflicting" ? "conflicting_kb" : k.status} />
                {k.rule_key && <span className="font-mono text-xs text-slate-500">{k.rule_key} v{k.version}</span>}{k.score !== undefined && <span className="text-xs text-slate-500">similarity {k.score}</span>}
                {k.valid_from && <span className="text-xs text-slate-500">valid from {k.valid_from}{k.valid_to ? ` to ${k.valid_to}` : ""}</span>}</div>
              <h3 className="mt-1 text-sm font-semibold text-slate-900">#{k.id} {k.title}</h3>
              <p className="mt-1 text-sm text-slate-600">{k.content}</p>
              {k.flags?.map((f: string) => <p key={f} className="mt-1 text-xs font-medium text-amber-800">⚠ {f}</p>)}
              {can("knowledge.edit") && (
                <div className="mt-2 flex gap-2 text-xs">{["current", "outdated", "draft", "disputed"].filter((s) => s !== k.status).map((s) => (
                  <button key={s} className="text-brand-700 hover:underline" disabled={s === "current" && k.kind === "business_rule" && user?.role !== "admin"} onClick={() => setStatus(k.id, s)}>mark {s}</button>))}</div>
              )}
            </div>))}
        </div>
        {can("knowledge.edit") && (
          <Card title="Add knowledge">
            <div className="space-y-2">
              <select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{kinds.map((k) => <option key={k}>{k}</option>)}</select>
              <input className="input" placeholder="Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
              <textarea className="input min-h-[100px]" placeholder="Content" value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} />
              <input className="input" placeholder="Rule key (optional, e.g. BR-COMP-001)" value={form.rule_key} onChange={(e) => setForm({ ...form, rule_key: e.target.value })} />
              <input className="input" placeholder="Valid from (YYYY-MM-DD)" value={form.valid_from} onChange={(e) => setForm({ ...form, valid_from: e.target.value })} />
              <input className="input" placeholder="Supersedes item # (optional)" value={form.supersedes_id} onChange={(e) => setForm({ ...form, supersedes_id: e.target.value })} />
              <button className="btn-primary w-full justify-center" disabled={form.title.length < 3 || form.content.length < 3} onClick={add}>Add</button>
              <p className="text-xs text-slate-500">Superseding marks the old item outdated, so the agent stops treating it as current.</p>
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}

export function Audit() {
  const [category, setCategory] = useState("");
  const path = `/api/audit${category ? `?category=${category}` : ""}`;
  const { data, error } = useApi<any[]>(path, [path]);
  const cats = ["decision", "tool", "approval", "status", "prd", "knowledge", "security", "auth", "admin", "feedback"];
  return (
    <div>
      <PageHeader title="Audit log" subtitle="Every AI decision, tool execution, approval and human action, with who did it and when."
        actions={<select className="input w-auto" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All categories</option>{cats.map((c) => <option key={c}>{c}</option>)}</select>} />
      <ErrorBox error={error} />
      <Card>{!data ? <Spinner /> : data.length === 0 ? <Empty>No entries.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full">
          <thead><tr className="border-b border-slate-100"><th className="th">Time</th><th className="th">Actor</th><th className="th">Category</th><th className="th">Action</th><th className="th">Detail</th><th className="th">Request</th></tr></thead>
          <tbody>{data.map((a) => (
            <tr key={a.id} className="border-b border-slate-50"><td className="td whitespace-nowrap text-xs text-slate-500">{fmtDate(a.created_at)}</td>
              <td className="td text-xs"><Badge tone={a.actor_type === "agent" ? "bg-brand-50 text-brand-700 ring-brand-100" : undefined}>{a.actor_type}</Badge> {a.actor}</td>
              <td className="td text-xs">{a.category}</td><td className="td font-mono text-xs">{a.action}</td><td className="td text-xs text-slate-700">{a.detail}</td>
              <td className="td text-xs">{a.request_id ? <Link className="text-brand-700" to={`/requests/${a.request_id}`}>#{a.request_id}</Link> : "–"}</td></tr>))}</tbody>
        </table></div>
      )}</Card>
    </div>
  );
}

