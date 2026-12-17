import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, GitPullRequest, Wrench } from "lucide-react";
import { ApprovalItem } from "../components/Approvals";
import { Badge, Card, DiffView, Empty, ErrorBox, Markdown, PageHeader, Spinner, StateBadge, StatusBadge, useApi } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function InvestigationReport() {
  const { id } = useParams();
  const { data: inv, error, reload } = useApi<any>(`/api/investigations/${id}`, [id]);
  const [openCall, setOpenCall] = useState<number | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (!inv) return <Spinner />;
  const pending = inv.approvals.filter((a: any) => a.status === "pending");
  const escalated = inv.status === "escalated";

  return (
    <div>
      <PageHeader title={`Investigation report #${inv.id}`}
        subtitle={<span className="flex flex-wrap items-center gap-2"><Link to={`/requests/${inv.request.id}`} className="text-brand-700">{inv.request.key} · {inv.request.title}</Link>
          <StateBadge value={inv.status} /><StatusBadge status={inv.request.status} /><Badge>{inv.kind.replace(/_/g, " ")}</Badge>
          {inv.workspace && <Badge>sandbox: {inv.workspace}</Badge>}</span>} />

      <div className={`mb-6 rounded-xl border p-4 ${escalated ? "border-red-200 bg-red-50" : inv.status === "verified" || inv.status === "concluded" ? "border-emerald-200 bg-emerald-50" : "border-violet-200 bg-violet-50"}`}>
        <div className="flex items-start gap-3">
          {escalated ? <AlertTriangle className="mt-0.5 h-5 w-5 text-red-600" /> : <CheckCircle2 className="mt-0.5 h-5 w-5 text-emerald-600" />}
          <div className="text-sm">
            {inv.root_cause && <p><strong>Root cause{escalated ? " (working hypothesis)" : ""}:</strong> {inv.root_cause}</p>}
            {inv.conclusion && <p className="mt-1">{inv.conclusion}</p>}
            {escalated && <p className="mt-1"><strong>Escalation reason:</strong> {inv.escalation_reason}</p>}
            {inv.next_action && <p className="mt-1"><strong>Next action:</strong> {inv.next_action}</p>}
            {inv.authorised_by && <p className="mt-1 text-xs text-slate-600">Sandbox changes authorised by {inv.authorised_by}.</p>}
          </div>
        </div>
      </div>

      {pending.length > 0 && <Card title="Approvals" className="mb-6"><div className="space-y-3">{pending.map((a: any) => <ApprovalItem key={a.id} a={a} onDone={reload} />)}</div></Card>}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Evidence">
          {inv.findings.length === 0 ? <Empty>No findings.</Empty> : (
            <ul className="space-y-2">{inv.findings.map((f: any, i: number) => (
              <li key={i} className="text-sm"><Badge>{f.kind}</Badge> <span className="text-slate-800">{f.claim}</span>
                {f.evidence.length > 0 && <span className="ml-1 text-xs text-slate-500">[tool calls {f.evidence.map((e: number) => <button key={e} className="text-brand-700 underline" onClick={() => setOpenCall(e)}>#{e}</button>).reduce((a: any, b: any) => [a, ", ", b])}]</span>}
              </li>))}</ul>
          )}
        </Card>
        <Card title="Hypotheses">
          {inv.hypotheses.length === 0 ? <Empty>None.</Empty> : (
            <ul className="space-y-3">{inv.hypotheses.map((h: any) => (
              <li key={h.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs">{h.id}</span><StateBadge value={h.status} />{h.pattern && <Badge>{h.pattern}</Badge>}<span className="text-xs text-slate-500">prior {h.prior} · cost {h.cost}</span></div>
                <p className="mt-1 text-slate-800">{h.statement}</p>
                {h.reason && <p className="mt-1 text-xs text-slate-500">{h.reason}</p>}
                {h.rule && <p className="mt-1 text-xs text-slate-500">Backed by: {h.rule}</p>}
              </li>))}</ul>
          )}
        </Card>
      </div>

      {inv.attempts.length > 0 && (
        <Card title={<span className="flex items-center gap-2"><Wrench className="h-4 w-4" />Fix attempts (real pytest runs in the sandbox)</span>} className="mt-6">
          {inv.baseline && <p className="mb-3 text-sm text-slate-600">Baseline before any change: {inv.baseline.passed} passed, {inv.baseline.failed} failed.</p>}
          <div className="space-y-4">{inv.attempts.map((a: any) => (
            <div key={a.n} className={`rounded-lg border p-3 ${a.outcome === "passed" ? "border-emerald-200" : "border-red-200"}`}>
              <div className="flex flex-wrap items-center gap-2 text-sm"><strong>Attempt {a.n}</strong><StateBadge value={a.outcome} /><Badge>{a.pattern}</Badge><span className="text-slate-600">{a.summary}</span></div>
              <div className="mt-2 grid gap-2 break-all text-xs text-slate-600 md:grid-cols-4">
                <div>Passed: <strong>{a.passed}</strong> · Failed: <strong>{a.failed}</strong></div>
                <div>Fixed: {a.fixed.join(", ") || "–"}</div><div>Regressions: <span className={a.regressions.length ? "font-semibold text-red-700" : ""}>{a.regressions.join(", ") || "none"}</span></div>
                <div>Pre-existing failures: {a.preexisting_failures.join(", ") || "none"}</div>
              </div>
              {a.failures.length > 0 && <div className="mt-2 space-y-1">{a.failures.map((f: any) => <div key={f.id} className="rounded bg-red-50 p-2 font-mono text-xs text-red-800">{f.id}: {f.message}</div>)}</div>}
              {a.analysis && <p className="mt-2 text-sm text-slate-700"><strong>Analysis:</strong> {a.analysis}</p>}
              <DiffView diff={a.diff} />
            </div>))}</div>
        </Card>
      )}

      {inv.suggested_patch && (
        <Card title="Candidate change needing a human decision (NOT applied)" className="mt-6">
          <p className="text-sm text-slate-700">{inv.suggested_patch.summary}</p><DiffView diff={inv.suggested_patch.diff} />
        </Card>
      )}

      {inv.pull_request && (
        <Card title={<span className="flex items-center gap-2"><GitPullRequest className="h-4 w-4" />Pull request #{inv.pull_request.id} · {inv.pull_request.branch}</span>}
          actions={<StateBadge value={inv.pull_request.status} />} className="mt-6">
          <Markdown text={inv.pull_request.body_md} />
        </Card>
      )}

      {inv.escalation_report && (
        <Card title="Escalation report" className="mt-6"><pre className="whitespace-pre-wrap text-xs text-slate-700">{inv.escalation_report}</pre></Card>
      )}

      <Card title={`Tool calls (${inv.tool_calls.length})`} className="mt-6">
        <table className="w-full">
          <thead><tr className="border-b border-slate-100"><th className="th">#</th><th className="th">Tool</th><th className="th">Purpose</th><th className="th">Result</th><th className="th">Latency</th></tr></thead>
          <tbody>{inv.tool_calls.map((t: any) => (
            <Fragment key={t.id}>
              <tr className={`cursor-pointer border-b border-slate-50 hover:bg-slate-50 ${openCall === t.id ? "bg-brand-50" : ""}`} onClick={() => setOpenCall(openCall === t.id ? null : t.id)}>
                <td className="td font-mono text-xs">{t.id}</td><td className="td font-mono text-xs">{t.tool}</td><td className="td">{t.purpose}</td>
                <td className="td">{t.ok ? <Badge tone="bg-emerald-50 text-emerald-800 ring-emerald-200">ok</Badge> : <Badge tone="bg-red-50 text-red-700 ring-red-200">error</Badge>}</td>
                <td className="td text-xs text-slate-500">{t.latency_ms} ms</td>
              </tr>
              {openCall === t.id && (
                <tr><td colSpan={5} className="bg-slate-50 p-3">
                  <div className="label">Arguments</div><pre className="max-h-48 overflow-auto rounded bg-white p-2 text-xs">{JSON.stringify(t.args, null, 2)}</pre>
                  <div className="label mt-2">Result</div><pre className="max-h-72 overflow-auto rounded bg-white p-2 text-xs">{JSON.stringify(t.result, null, 2)}</pre>
                </td></tr>
              )}
            </Fragment>
          ))}</tbody>
        </table>
      </Card>
    </div>
  );
}
