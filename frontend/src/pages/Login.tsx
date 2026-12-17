import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Bot } from "lucide-react";
import { api, type User } from "../api";
import { useAuth } from "../auth";
import { ErrorBox } from "../components/ui";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<User[]>([]);

  useEffect(() => { api<User[]>("/api/auth/demo-users").then(setDemo).catch(() => setDemo([])); }, []);

  async function submit(e?: FormEvent, asEmail?: string) {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(asEmail || email, asEmail ? "demo1234" : password);
      navigate("/");
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-900 to-brand-900 p-6">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-2xl bg-white shadow-2xl md:grid-cols-2">
        <div className="bg-slate-900 p-8 text-slate-300">
          <div className="flex items-center gap-2 text-white"><span className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-600"><Bot className="h-5 w-5" /></span><span className="text-lg font-semibold">ResolveAI</span></div>
          <h2 className="mt-8 text-2xl font-semibold text-white">Autonomous product & engineering agent</h2>
          <p className="mt-3 text-sm leading-6">Business teams describe problems in plain language. ResolveAI asks what is missing, classifies the request, investigates bugs in a safe sandbox, writes PRDs for new requirements and tracks everything to closure, with humans approving every sensitive step.</p>
          <ul className="mt-6 space-y-2 text-sm">
            <li>• Evidence-based investigation with real tools</li><li>• Fixes verified by real tests, never claimed</li>
            <li>• Role-based approvals and a full audit trail</li>
          </ul>
        </div>
        <div className="p-8">
          <h1 className="text-lg font-semibold text-slate-900">Sign in</h1>
          <p className="mt-1 text-sm text-slate-500">Demo environment. All demo accounts use the password <code className="rounded bg-slate-100 px-1">demo1234</code>.</p>
          <form className="mt-6 space-y-4" onSubmit={submit}>
            <ErrorBox error={error} />
            <div><label className="label" htmlFor="email">Email</label><input id="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></div>
            <div><label className="label" htmlFor="password">Password</label><input id="password" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></div>
            <button className="btn-primary w-full justify-center py-2" disabled={busy || !email || !password}>Sign in</button>
          </form>
          {demo.length > 0 && (
            <div className="mt-6">
              <div className="label">Or continue as a demo user</div>
              <div className="space-y-2">
                {demo.map((u) => (
                  <button key={u.id} className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-left text-sm hover:border-brand-500 hover:bg-brand-50" disabled={busy} onClick={() => submit(undefined, u.email)}>
                    <span><span className="font-medium text-slate-900">{u.name}</span><span className="block text-xs text-slate-500">{u.title}</span></span>
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs capitalize text-slate-700">{u.role}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
