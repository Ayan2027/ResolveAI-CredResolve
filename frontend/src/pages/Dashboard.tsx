import { Link } from "react-router-dom";
import { PlusCircle } from "lucide-react";
import type { RequestSummary } from "../api";
import { useAuth } from "../auth";
import { Card, CategoryBadge, Empty, ErrorBox, PageHeader, RequestLink, Spinner, Stat, StatusBadge, timeAgo, useApi } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function Dashboard() {
  const { user } = useAuth();
  const m = useApi<any>("/api/dashboard/metrics");
  const reqs = useApi<RequestSummary[]>("/api/requests");
  const approvals = useApi<any[]>("/api/approvals?status=pending");
  const metrics = m.data;
  return (
    <div>
      <PageHeader title={`Good to see you, ${user?.name.split(" ")[0]}`} subtitle="What the agent is working on right now."
        actions={<Link to="/requests/new" className="btn-primary"><PlusCircle className="h-4 w-4" />New request</Link>} />
      <ErrorBox error={m.error || reqs.error} />
      {!metrics ? <Spinner /> : (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-7">
          <Stat label="Total requests" value={metrics.total_requests} />
          <Stat label="Bugs identified" value={metrics.bugs} tone="text-red-600" />
          <Stat label="Product requirements" value={metrics.product_requirements} tone="text-indigo-600" />
          <Stat label="Issues resolved" value={metrics.resolved} tone="text-emerald-600" />
          <Stat label="Issues escalated" value={metrics.escalated} tone="text-red-600" />
          <Stat label="Pending approvals" value={metrics.pending_approvals} tone="text-violet-600" />
          <Stat label="Avg resolution" value={metrics.avg_resolution_hours != null ? `${metrics.avg_resolution_hours} h` : "–"}
            hint={metrics.resolved_count_for_avg ? `over ${metrics.resolved_count_for_avg} resolved` : "no resolved requests yet"} />
        </div>
      )}
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Recent requests" className="lg:col-span-2" actions={<Link className="text-sm text-brand-700 hover:underline" to="/workflow">View all</Link>}>
          {!reqs.data ? <Spinner /> : reqs.data.length === 0 ? <Empty>No requests yet.</Empty> : (
            <table className="w-full">
              <thead><tr className="border-b border-slate-100"><th className="th">Request</th><th className="th">Category</th><th className="th">Status</th><th className="th">Owner</th><th className="th">Updated</th></tr></thead>
              <tbody>
                {reqs.data.slice(0, 8).map((r) => (
                  <tr key={r.id} className="border-b border-slate-50 last:border-0">
                    <td className="td"><RequestLink r={r} /></td><td className="td"><CategoryBadge category={r.category} /></td>
                    <td className="td"><StatusBadge status={r.status} /></td><td className="td text-slate-600">{r.owner.name}</td>
                    <td className="td text-slate-500">{timeAgo(r.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <div className="space-y-6">
          <Card title="Waiting for a human" actions={<Link className="text-sm text-brand-700 hover:underline" to="/approvals">All approvals</Link>}>
            {!approvals.data ? <Spinner /> : approvals.data.length === 0 ? <Empty>Nothing pending.</Empty> : (
              <ul className="space-y-3">
                {approvals.data.slice(0, 5).map((a) => (
                  <li key={a.id} className="text-sm">
                    <div className="font-medium text-slate-800">{a.title}</div>
                    <div className="text-xs text-slate-500">Needs: {a.required_roles.join(" or ")} · {a.request ? <Link className="text-brand-700" to={`/requests/${a.request.id}`}>{a.request.key}</Link> : "–"}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {metrics && (
            <Card title="Agent operations">
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div><dt className="text-slate-500">Investigations</dt><dd className="font-semibold">{metrics.investigations}</dd></div>
                <div><dt className="text-slate-500">Tool calls</dt><dd className="font-semibold">{metrics.tool_calls} <span className="text-xs font-normal text-slate-500">({metrics.tool_failures} failed)</span></dd></div>
                <div><dt className="text-slate-500">Avg tool latency</dt><dd className="font-semibold">{metrics.avg_tool_latency_ms ?? "–"} ms</dd></div>
                <div><dt className="text-slate-500">LLM cost</dt><dd className="font-semibold">${metrics.llm_cost_usd} <span className="text-xs font-normal text-slate-500">({metrics.llm_calls} calls)</span></dd></div>
              </dl>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
