import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowRight, Bot, CheckCircle2, FileText, FlaskConical, MessageSquare, RefreshCw, XCircle } from "lucide-react";
import { api, CATEGORY_LABELS, STATUS_LABELS, STATUSES } from "../api";
import { useAuth } from "../auth";
import { ApprovalItem } from "../components/Approvals";
import {
  Badge, Card, CategoryBadge, Confidence, Empty, ErrorBox, fmtDate, PageHeader, Spinner, StateBadge, StatusBadge, timeAgo, useApi,
} from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function Workspace() {
  const { id } = useParams();
  const { user, can } = useAuth();
  const { data: r, error, reload } = useApi<any>(`/api/requests/${id}`, [id]);
  const users = useApi<any[]>("/api/admin/users");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [note, setNote] = useState("");
  const [blocker, setBlocker] = useState("");
  const [reCat, setReCat] = useState("");
  const [reason, setReason] = useState("");
  const [feedback, setFeedback] = useState("");

  async function act(label: string, path: string, body: unknown) {
    setBusy(label);
    setErr(null);
    try { await api(path, { body }); await reload(); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  }

  if (error) return <ErrorBox error={error} />;
  if (!r) return <Spinner />;
  const cls = r.classifications[r.classifications.length - 1];
  const isRequester = user?.id === r.requester.id;
  const pendingApprovals = r.approvals.filter((a: any) => a.status === "pending");

  return (
    <div>
      <PageHeader
        title={<span className="flex flex-wrap items-center gap-2">{r.key} · {r.title}</span>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={r.status} /><CategoryBadge category={r.category} /><Confidence value={r.confidence} />
          <span>Requested by {r.requester.name} · owner <strong>{r.owner.name}</strong> · updated {timeAgo(r.updated_at)}</span></span>}
        actions={<>
          <Link to={`/requests/${r.id}/conversation`} className="btn-secondary"><MessageSquare className="h-4 w-4" />Conversation</Link>
          {r.investigations.length > 0 && <Link to={`/investigations/${r.investigations[r.investigations.length - 1].id}`} className="btn-secondary"><FlaskConical className="h-4 w-4" />Investigation report</Link>}
          {r.prds.length > 0 && <Link to={`/prds/${r.prds[0].id}`} className="btn-secondary"><FileText className="h-4 w-4" />PRD</Link>}
        </>} />
      <ErrorBox error={err} />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title="Original request"><p className="text-sm text-slate-700">{r.description}</p></Card>

          {pendingApprovals.length > 0 && (
            <Card title={`Waiting for approval (${pendingApprovals.length})`}>
              <div className="space-y-3">{pendingApprovals.map((a: any) => <ApprovalItem key={a.id} a={a} onDone={reload} />)}</div>
            </Card>
          )}

          <Card title="AI classification" actions={cls && <Badge>{cls.stage}</Badge>}>
            {!cls ? <Empty>Not classified yet.</Empty> : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-3"><CategoryBadge category={cls.category} /><Confidence value={cls.confidence} /><span className="text-xs text-slate-500">source: {cls.source}</span></div>
                <p className="text-sm text-slate-700">{cls.explanation}</p>
                {cls.evidence.length > 0 && <div><div className="label">Supporting evidence</div><ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{cls.evidence.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul></div>}
                {cls.alternatives.length > 0 && <div><div className="label">Alternatives considered</div><div className="flex flex-wrap gap-2">{cls.alternatives.map((a: any) => <span key={a.category} className="text-xs text-slate-600">{a.label} {Math.round(a.confidence * 100)}%</span>)}</div></div>}
                {r.classifications.length > 1 && (
                  <div><div className="label">Classification history</div>
                    <ol className="space-y-1.5 text-sm">
                      {r.classifications.map((c: any) => (
                        <li key={c.id} className="flex flex-wrap items-center gap-2"><span className="text-xs text-slate-400">{fmtDate(c.created_at)}</span><CategoryBadge category={c.category} /><span className="text-xs text-slate-500">{Math.round(c.confidence * 100)}% · {c.source} · {c.stage}</span></li>
                      ))}
                    </ol>
                  </div>
                )}
                <details className="rounded-lg bg-slate-50 p-3 text-sm">
                  <summary className="cursor-pointer font-medium text-slate-700">Classification wrong? Correct it (the agent learns from this)</summary>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <select className="input max-w-xs" value={reCat} onChange={(e) => setReCat(e.target.value)}>
                      <option value="">Choose category…</option>{Object.entries(CATEGORY_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                    <input className="input max-w-sm" placeholder="Why? (required)" value={reason} onChange={(e) => setReason(e.target.value)} />
                    <button className="btn-secondary" disabled={!reCat || reason.length < 3 || !!busy} onClick={() => act("re", `/api/requests/${r.id}/reclassify`, { category: reCat, reason })}>Save correction</button>
                  </div>
                </details>
              </div>
            )}
          </Card>

          {r.investigations.map((inv: any) => (
            <Card key={inv.id} title={<span className="flex items-center gap-2"><Bot className="h-4 w-4 text-brand-600" />Investigation #{inv.id} · {inv.kind.replace(/_/g, " ")}</span>}
              actions={<><StateBadge value={inv.status} /><Link to={`/investigations/${inv.id}`} className="text-sm text-brand-700 hover:underline">Full report <ArrowRight className="inline h-3 w-3" /></Link></>}>
              {inv.root_cause && <p className="text-sm"><span className="font-semibold">Root cause: </span>{inv.root_cause}</p>}
              {inv.conclusion && <p className="mt-2 text-sm text-slate-700">{inv.conclusion}</p>}
              {inv.next_action && <p className="mt-2 rounded-lg bg-brand-50 p-2 text-sm text-brand-900"><strong>Next action:</strong> {inv.next_action}</p>}
              <ol className="mt-4 space-y-2 border-l-2 border-slate-200 pl-4">
                {inv.steps.map((s: any, i: number) => (
                  <li key={i} className="relative text-sm">
                    <span className="absolute -left-[22px] top-1.5 h-2.5 w-2.5 rounded-full bg-brand-500" />
                    <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">{s.phase}</span>
                    <span className="font-medium text-slate-800">{s.title}</span>
                    {s.detail && <div className="mt-0.5 text-xs text-slate-500">{s.detail}</div>}
                  </li>
                ))}
              </ol>
              {can("request.assign_owner") && <button className="btn-secondary mt-4" disabled={!!busy} onClick={() => act("inv", `/api/requests/${r.id}/investigate`, {})}><RefreshCw className="h-4 w-4" />{busy === "inv" ? "Re-running…" : "Re-run investigation"}</button>}
            </Card>
          ))}

          {r.tasks.length > 0 && (
            <Card title="Engineering tasks" actions={<Link to="/tasks" className="text-sm text-brand-700">Task board</Link>}>
              <ul className="divide-y divide-slate-100">{r.tasks.map((t: any) => <li key={t.id} className="flex items-center justify-between py-2 text-sm"><span><span className="font-mono text-xs text-slate-500">{t.key}</span> {t.title}</span><StateBadge value={t.status} /></li>)}</ul>
            </Card>
          )}

          <Card title="Decision history">
            {r.history.length === 0 ? <Empty>No history.</Empty> : (
              <ol className="space-y-2">
                {r.history.map((h: any) => (
                  <li key={h.id} className="grid grid-cols-[130px_1fr] gap-3 text-sm">
                    <span className="text-xs text-slate-400">{fmtDate(h.created_at)}</span>
                    <span><span className="font-medium text-slate-800">{h.actor}</span> <span className="text-slate-500">· {h.action.replace(/_/g, " ")}</span><div className="text-slate-600">{h.detail}</div></span>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Ownership & status">
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-slate-500">Status</dt><dd><StatusBadge status={r.status} /></dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Owner</dt><dd className="font-medium">{r.owner.name}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Created</dt><dd>{fmtDate(r.created_at)}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Last updated</dt><dd>{fmtDate(r.updated_at)}</dd></div>
            </dl>
            <div className="mt-4 space-y-2">
              <div className="label">Update status</div>
              <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">Choose…</option>{STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
              </select>
              <input className="input" placeholder="Note" value={note} onChange={(e) => setNote(e.target.value)} />
              <button className="btn-secondary w-full justify-center" disabled={!status || !!busy} onClick={() => act("st", `/api/requests/${r.id}/status`, { status, note })}>Update status</button>
            </div>
            {can("request.assign_owner") && users.data && (
              <div className="mt-4"><div className="label">Assign owner</div>
                <select className="input" value={r.owner.id ?? ""} onChange={(e) => act("own", `/api/requests/${r.id}/assign`, { owner_id: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">ResolveAI agent</option>{users.data.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.role})</option>)}
                </select>
              </div>
            )}
          </Card>

          <Card title="Pending actions">
            {r.pending_actions.length === 0 ? <p className="text-sm text-slate-500">None.</p> : <ul className="list-disc space-y-1 pl-5 text-sm">{r.pending_actions.map((p: string) => <li key={p}>{p}</li>)}</ul>}
          </Card>

          <Card title="Blockers">
            {r.blockers.length === 0 ? <p className="text-sm text-slate-500">No blockers.</p> : (
              <ul className="space-y-2 text-sm">{r.blockers.map((b: string) => (
                <li key={b} className="flex items-start justify-between gap-2 rounded-lg bg-red-50 p-2 text-red-800"><span>{b}</span>
                  <button className="text-xs underline" onClick={() => act("b", `/api/requests/${r.id}/blockers`, { blocker: b, remove: true })}>clear</button></li>))}</ul>
            )}
            <div className="mt-3 flex gap-2"><input className="input" placeholder="Add blocker" value={blocker} onChange={(e) => setBlocker(e.target.value)} />
              <button className="btn-secondary" disabled={blocker.length < 3} onClick={() => { act("b", `/api/requests/${r.id}/blockers`, { blocker }); setBlocker(""); }}>Add</button></div>
          </Card>

          {(r.status === "resolved" || r.status === "closed") && (isRequester || can("request.assign_owner")) && (
            <Card title="Validate the resolution">
              <p className="text-sm text-slate-600">Does the delivered solution fix the original problem?</p>
              <input className="input mt-2" placeholder="Comment" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              <div className="mt-2 flex gap-2">
                <button className="btn-success" disabled={!!busy || r.status === "closed"} onClick={() => act("ok", `/api/requests/${r.id}/confirm-resolution`, { fixed: true, comment: feedback })}><CheckCircle2 className="h-4 w-4" />Yes, solved</button>
                <button className="btn-danger" disabled={!!busy} onClick={() => act("no", `/api/requests/${r.id}/confirm-resolution`, { fixed: false, comment: feedback })}><XCircle className="h-4 w-4" />No, reopen</button>
              </div>
            </Card>
          )}

          {r.context?.slots && Object.keys(r.context.slots).length > 0 && (
            <Card title="What the agent knows" actions={<Link className="text-sm text-brand-700" to={`/requests/${r.id}/conversation`}>Details</Link>}>
              <FactList ctx={r.context} />
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

export function FactList({ ctx }: { ctx: any }) {
  const show = (v: any): string => {
    if (v == null) return "";
    if (typeof v !== "object") return String(v);
    if ("from" in v) return `${v.from} → ${v.to}`;
    if ("region" in v) return v.region === "ALL" ? "All regions" : v.region;
    if ("value" in v) return v.raw || `${v.value} ${v.unit || ""}`;
    return JSON.stringify(v);
  };
  return (
    <dl className="space-y-2 text-sm">
      {Object.entries(ctx.slots || {}).map(([k, v]: any) => (
        <div key={k}><dt className="text-xs font-semibold uppercase text-slate-500">{k.replace(/_/g, " ")}</dt><dd className="text-slate-800">{show(v.value)}</dd></div>
      ))}
      {(ctx.unknown || []).map((u: string) => <div key={u}><dt className="text-xs font-semibold uppercase text-slate-500">{u.replace(/_/g, " ")}</dt><dd className="italic text-slate-400">unknown (asked, requester could not say)</dd></div>)}
    </dl>
  );
}
