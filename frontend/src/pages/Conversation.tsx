import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Bot, Send, User as UserIcon } from "lucide-react";
import { api } from "../api";
import { Card, CategoryBadge, Confidence, ErrorBox, Markdown, PageHeader, Spinner, StatusBadge, timeAgo, useApi } from "../components/ui";
import { FactList } from "./Workspace";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function Conversation() {
  const { id } = useParams();
  const { data: r, error, setData } = useApi<any>(`/api/requests/${id}`, [id]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView?.({ behavior: "smooth" }); }, [r?.messages?.length]);

  async function send() {
    if (!text.trim()) return;
    setBusy(true);
    setErr(null);
    try { setData(await api(`/api/requests/${id}/messages`, { body: { content: text } })); setText(""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  if (error) return <ErrorBox error={error} />;
  if (!r) return <Spinner />;
  const ctx = r.context || {};
  const lastQ = [...r.messages].reverse().find((m: any) => m.role === "assistant");
  const closed = r.status === "closed";

  return (
    <div>
      <PageHeader title={<>Requirement gathering · <Link className="text-brand-700" to={`/requests/${r.id}`}>{r.key}</Link></>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={r.status} /><CategoryBadge category={r.category} /><Confidence value={r.confidence} />
          <span>Path: {(ctx.profile || "–").replace(/_/g, " ")}</span></span>}
        actions={<Link to={`/requests/${r.id}`} className="btn-secondary">Open workspace</Link>} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Conversation">
          <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
            {r.messages.map((m: any) => (
              <div key={m.id} className={`flex gap-3 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
                <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${m.role === "user" ? "bg-slate-200" : "bg-brand-600 text-white"}`}>
                  {m.role === "user" ? <UserIcon className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
                </div>
                <div className={`max-w-[85%] rounded-xl px-4 py-3 ${m.role === "user" ? "bg-brand-600 text-white" : "border border-slate-200 bg-slate-50"}`}>
                  {m.role === "user" ? <p className="whitespace-pre-wrap text-sm">{m.content}</p> : <Markdown text={m.content} />}
                  <div className={`mt-1 text-[11px] ${m.role === "user" ? "text-brand-100" : "text-slate-400"}`}>
                    {m.role === "user" ? m.author?.name : "ResolveAI"} · {timeAgo(m.created_at)}
                    {m.meta?.type && m.role === "assistant" && <> · {m.meta.type.replace(/_/g, " ")}</>}
                    {m.meta?.investigation_id && <> · <Link className="underline" to={`/investigations/${m.meta.investigation_id}`}>report</Link></>}
                    {m.meta?.prd_id && <> · <Link className="underline" to={`/prds/${m.meta.prd_id}`}>PRD</Link></>}
                  </div>
                </div>
              </div>
            ))}
            {busy && <div className="flex items-center gap-2 text-sm text-slate-500"><Bot className="h-4 w-4 animate-pulse" />ResolveAI is thinking and may be running tools…</div>}
            <div ref={end} />
          </div>
          <ErrorBox error={err} />
          <div className="mt-4 flex gap-2 border-t border-slate-100 pt-4">
            <textarea className="input min-h-[60px]" placeholder={closed ? "This request is closed." : lastQ?.meta?.type === "question" ? "Answer the questions above…" : "Add information or ask a follow-up…"}
              value={text} disabled={closed || busy} onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
            <button className="btn-primary self-end" disabled={busy || closed || !text.trim()} onClick={send}><Send className="h-4 w-4" />Send</button>
          </div>
        </Card>
        <div className="space-y-6">
          <Card title="Gathered facts (memory)"><FactList ctx={ctx} /></Card>
          {(ctx.contradictions || []).length > 0 && (
            <Card title="Contradictions">
              <ul className="space-y-2 text-sm">{ctx.contradictions.map((c: any, i: number) => (
                <li key={i} className={`rounded-lg p-2 ${c.status === "open" ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-600"}`}>
                  <strong>{c.slot.replace(/_/g, " ")}</strong>: {JSON.stringify(c.previous?.value ?? c.previous)} vs {JSON.stringify(c.new?.value ?? c.new)} · {c.status}{c.resolved_to ? ` (kept ${c.resolved_to})` : ""}
                </li>))}</ul>
            </Card>
          )}
          {(ctx.assumptions || []).length > 0 && <Card title="Assumptions"><ul className="list-disc pl-5 text-sm">{ctx.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul></Card>}
          <Card title="How this works">
            <p className="text-sm text-slate-600">The agent asks only for what it is still missing, never re-asks something you've told it, and flags contradictions instead of overwriting them. Once it has enough, it investigates (bugs) or drafts a PRD (product requirements).</p>
          </Card>
        </div>
      </div>
    </div>
  );
}
