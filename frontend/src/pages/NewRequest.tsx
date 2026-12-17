import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Send, Sparkles } from "lucide-react";
import { api } from "../api";
import { Card, ErrorBox, PageHeader } from "../components/ui";

const EXAMPLES = [
  "The collection dashboard is showing incorrect numbers.",
  "We need AI to improve agent productivity.",
  "The system is not allowing agents to call customers after 7 PM. Please fix this.",
  "The agent leaderboard recovery rate is wrong – Rahul (AG02) is showing 202.06% for 1 Dec to 14 Dec.",
  "Customers are not receiving WhatsApp messages.",
];

export default function NewRequest() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ id: number }>("/api/requests", { body: { description: text } });
      navigate(`/requests/${r.id}/conversation`);
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Create a new request" subtitle="Describe the problem in your own words. You don't need to know whether it is a bug or a feature: the agent works that out and asks for anything it needs." />
      <ErrorBox error={error} />
      <Card>
        <label className="label" htmlFor="desc">What's the problem?</label>
        <textarea id="desc" className="input min-h-[140px]" placeholder="e.g. The collection numbers on the dashboard don't match finance…" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} />
        <div className="mt-3 flex items-center justify-between">
          <span className="text-xs text-slate-500">{text.length}/4000</span>
          <button className="btn-primary" disabled={busy || text.trim().length < 8} onClick={submit}><Send className="h-4 w-4" />{busy ? "Analysing…" : "Submit to ResolveAI"}</button>
        </div>
      </Card>
      <Card title={<span className="flex items-center gap-1.5"><Sparkles className="h-4 w-4 text-brand-600" />Examples from the assignment</span>} className="mt-6">
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((e) => <button key={e} className="rounded-full border border-slate-200 px-3 py-1 text-left text-xs text-slate-700 hover:border-brand-500 hover:bg-brand-50" onClick={() => setText(e)}>{e}</button>)}
        </div>
      </Card>
    </div>
  );
}
