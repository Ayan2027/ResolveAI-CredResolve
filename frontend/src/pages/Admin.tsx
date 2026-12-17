import { useEffect, useState } from "react";
import { Play, RotateCcw, Save } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, Card, ErrorBox, PageHeader, Spinner, useApi } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

const fmtInr = (n: number) => "₹" + Number(n).toLocaleString("en-IN");

export default function Admin() {
  const { can, user } = useAuth();
  const s = useApi<any>("/api/admin/settings");
  const users = useApi<any[]>("/api/admin/users");
  const evals = useApi<any>("/api/admin/evaluations/latest");
  const sandbox = useApi<any>("/api/sandbox/overview");
  const [runtime, setRuntime] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const isAdmin = can("admin.settings");

  useEffect(() => { if (s.data) setRuntime(s.data.runtime); }, [s.data]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    setErr(null); setMsg(null);
    try { await fn(); setMsg(ok); } catch (e) { setErr((e as Error).message); }
  }

  return (
    <div>
      <PageHeader title="Admin & settings" subtitle={isAdmin ? "Runtime policy, users and roles, AI engine, evaluations and the sandbox." : "Read-only view: only Admins can change settings."} />
      <ErrorBox error={err || s.error} />
      {msg && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="AI engine">
          {!s.data ? <Spinner /> : (
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-slate-500">Provider</dt><dd className="font-medium">{s.data.llm.provider}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Model / policy</dt><dd className="font-mono text-xs">{s.data.llm.model}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Configured</dt><dd>{s.data.llm.configured}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Database</dt><dd>{s.data.environment.database}</dd></div>
              {s.data.llm.warning && <p className="rounded bg-amber-50 p-2 text-xs text-amber-800">{s.data.llm.warning}</p>}
              <p className="text-xs text-slate-500">{s.data.llm.mock ? "Mock mode: decisions come from a deterministic policy that reasons over real tool results. No language model output is presented as such." : "LLM mode: the model proposes; the harness executes tools, enforces approvals and decides success from real test results."} Switch with LLM_PROVIDER / ANTHROPIC_API_KEY in .env.</p>
            </dl>
          )}
        </Card>
        <Card title="Agent policy" actions={isAdmin && runtime && <button className="btn-primary" onClick={() => run(() => api("/api/admin/settings", { method: "PUT", body: { values: runtime } }).then(() => s.reload()), "Settings saved")}><Save className="h-4 w-4" />Save</button>}>
          {!runtime ? <Spinner /> : (
            <div className="space-y-3 text-sm">
              {[["require_approval_for_sandbox_patch", "Require Engineer/Admin approval before applying sandbox patches"], ["auto_start_investigation", "Start investigations automatically when enough information is gathered"]].map(([k, label]) => (
                <label key={k} className="flex items-center justify-between gap-3"><span>{label}</span><input type="checkbox" disabled={!isAdmin} checked={!!runtime[k]} onChange={(e) => setRuntime({ ...runtime, [k]: e.target.checked })} /></label>
              ))}
              <label className="flex items-center justify-between gap-3"><span>Max fix attempts before escalation</span><input className="input w-20" type="number" min={1} max={5} disabled={!isAdmin} value={runtime.max_fix_attempts} onChange={(e) => setRuntime({ ...runtime, max_fix_attempts: Number(e.target.value) })} /></label>
              <label className="flex items-center justify-between gap-3"><span>Duplicate similarity threshold</span><input className="input w-20" type="number" step="0.05" min={0.3} max={0.95} disabled={!isAdmin} value={runtime.duplicate_similarity_threshold} onChange={(e) => setRuntime({ ...runtime, duplicate_similarity_threshold: Number(e.target.value) })} /></label>
            </div>
          )}
        </Card>
        <Card title="Users & roles">
          {!users.data ? <Spinner /> : (
            <table className="w-full"><thead><tr className="border-b border-slate-100"><th className="th">User</th><th className="th">Role</th><th className="th">Active</th></tr></thead>
              <tbody>{users.data.map((u) => (
                <tr key={u.id} className="border-b border-slate-50"><td className="td"><div className="font-medium">{u.name}</div><div className="text-xs text-slate-500">{u.email} · {u.title}</div></td>
                  <td className="td">{isAdmin ? <select className="input w-auto" value={u.role} disabled={u.id === user?.id}
                    onChange={(e) => run(() => api(`/api/admin/users/${u.id}`, { method: "PATCH", body: { role: e.target.value } }).then(() => users.reload()), `Role updated for ${u.name}`)}>
                    {["admin", "engineer", "business"].map((r) => <option key={r}>{r}</option>)}</select> : <Badge>{u.role}</Badge>}</td>
                  <td className="td">{isAdmin ? <input type="checkbox" checked={u.active} disabled={u.id === user?.id} onChange={(e) => run(() => api(`/api/admin/users/${u.id}`, { method: "PATCH", body: { active: e.target.checked } }).then(() => users.reload()), "User updated")} /> : (u.active ? "yes" : "no")}</td></tr>))}</tbody></table>
          )}
          <div className="mt-3 text-xs text-slate-500"><strong>Admin</strong>: settings, users, conflict resolution, approving rules. <strong>Engineer</strong>: authorise sandbox patches, review PRs, update tasks, edit knowledge. <strong>Business</strong>: raise requests, approve PRDs. Nobody (including the agent) has production write access.</div>
        </Card>
        <Card title="Sample collection dashboard (sandbox, unpatched)">
          {!sandbox.data ? <Spinner label="Starting sandbox reference copy…" /> : (
            <div className="text-sm">
              <div className="grid grid-cols-3 gap-3">
                <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Collected 1–7 Dec</div><div className="text-lg font-semibold">{fmtInr(sandbox.data.summary.collected_amount)}</div></div>
                <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Payments</div><div className="text-lg font-semibold">{sandbox.data.summary.payment_count}</div></div>
                <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Efficiency</div><div className="text-lg font-semibold">{sandbox.data.summary.collection_efficiency_pct}%</div></div>
              </div>
              <div className="label mt-3">Agent leaderboard, recovery rate 1–7 Dec</div>
              <ul className="space-y-1">{sandbox.data.leaderboard.map((r: any) => <li key={r.agent_id} className="flex justify-between"><span>{r.agent_name} ({r.agent_id})</span><span className={r.recovery_rate_pct > 100 ? "font-semibold text-red-700" : ""}>{r.recovery_rate_pct}%</span></li>)}</ul>
              <p className="mt-2 text-xs text-slate-500">Calling window: {sandbox.data.calling_policy.window_start}–{sandbox.data.calling_policy.window_end} ({sandbox.data.calling_policy.timezone}, rule {sandbox.data.calling_policy.source_rule}). {sandbox.data.note}</p>
              {isAdmin && <button className="btn-secondary mt-3" onClick={() => run(() => api("/api/admin/reset-workspaces", { body: {} }).then(() => sandbox.reload()), "Sandbox workspaces reset")}><RotateCcw className="h-4 w-4" />Reset sandbox workspaces</button>}
            </div>
          )}
        </Card>
        <Card title="AI evaluation" className="xl:col-span-2"
          actions={isAdmin && <button className="btn-primary" disabled={running} onClick={() => { setRunning(true); run(() => api("/api/admin/evaluations/run", { body: {} }).then(() => evals.reload()), "Evaluation finished").finally(() => setRunning(false)); }}><Play className="h-4 w-4" />{running ? "Running (about 1–2 min)…" : "Run evaluation"}</button>}>
          {!evals.data ? <Spinner /> : !evals.data.available ? <p className="text-sm text-slate-500">No evaluation results yet.</p> : (
            <div>
              <p className="mb-3 text-xs text-slate-500">Last run {new Date(evals.data.generated_at).toLocaleString()} · provider {evals.data.provider.provider} · {evals.data.duration_s}s. Every number is a count of cases that actually passed in that run.</p>
              <table className="w-full"><thead><tr className="border-b border-slate-100"><th className="th">Metric</th><th className="th">Passed</th><th className="th">Score</th><th className="th">Failing cases</th></tr></thead>
                <tbody>{Object.entries(evals.data.metrics).map(([k, m]: any) => (
                  <tr key={k} className="border-b border-slate-50"><td className="td font-medium">{k.replace(/_/g, " ")}</td><td className="td">{m.passed}/{m.total}</td>
                    <td className="td"><span className={m.score >= 0.9 ? "text-emerald-700" : m.score >= 0.7 ? "text-amber-700" : "text-red-700"}>{Math.round(m.score * 100)}%</span>{m.precision != null && <span className="ml-2 text-xs text-slate-500">P {m.precision} / R {m.recall}</span>}</td>
                    <td className="td text-xs text-slate-600">{m.cases.filter((c: any) => !c.passed).map((c: any) => `${c.id}: ${c.detail}`).join(" | ") || "–"}</td></tr>))}</tbody></table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
