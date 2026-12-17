import { useState } from "react";
import { Link } from "react-router-dom";
import { Check, X } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { DiffView, StateBadge, fmtDate } from "./ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function ApprovalItem({ a, onDone }: { a: any; onDone: () => void }) {
  const { user } = useAuth();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const allowed = user && a.required_roles.includes(user.role) && a.status === "pending";

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try { await api(`/api/approvals/${a.id}/decide`, { body: { decision, comment } }); onDone(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-sm font-medium text-slate-900">{a.title}</div>
          <div className="mt-0.5 text-xs text-slate-500">
            {a.kind.replace(/_/g, " ")} · requested by {a.requested_by} · {fmtDate(a.created_at)}
            {a.request && <> · <Link to={`/requests/${a.request.id}`} className="text-brand-700">{a.request.key}</Link></>}
          </div>
        </div>
        <StateBadge value={a.status} />
      </div>
      {a.summary && <p className="mt-2 whitespace-pre-line text-sm text-slate-700">{a.summary}</p>}
      {a.payload?.diff && (
        <button className="mt-2 text-xs font-medium text-brand-700" onClick={() => setShowDiff(!showDiff)}>{showDiff ? "Hide" : "Show"} proposed diff</button>
      )}
      {showDiff && <DiffView diff={a.payload.diff} />}
      {a.kind === "conflict_resolution" && a.status === "pending" && (
        <p className="mt-2 text-xs text-slate-500">Resolve this from the PRD page (keep, accept or merge with rationale).</p>
      )}
      {a.status !== "pending" && a.decided_by && (
        <p className="mt-2 text-xs text-slate-500">Decided by {a.decided_by.name} {a.comment ? `– “${a.comment}”` : ""} · {fmtDate(a.decided_at)}</p>
      )}
      {a.status === "pending" && a.kind !== "conflict_resolution" && (
        allowed ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <input className="input max-w-sm" placeholder="Comment (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
            <button className="btn-success" disabled={busy} onClick={() => decide("approve")}><Check className="h-4 w-4" />{busy ? "Working…" : "Approve"}</button>
            <button className="btn-danger" disabled={busy} onClick={() => decide("reject")}><X className="h-4 w-4" />Reject</button>
          </div>
        ) : <p className="mt-2 text-xs text-amber-700">Waiting for: {a.required_roles.join(" or ")}. Your role ({user?.role}) cannot decide this.</p>
      )}
      {busy && a.kind === "sandbox_patch" && <p className="mt-2 text-xs text-slate-500">Applying patch in the sandbox and running the test suite…</p>}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
