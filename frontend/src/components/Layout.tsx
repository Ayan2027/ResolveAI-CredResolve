import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  BookOpen, Bot, CheckSquare, ClipboardList, FileText, Gauge, KanbanSquare, LogOut, Bell, PlusCircle, ScrollText, Settings, ShieldCheck,
} from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { timeAgo } from "./ui";

/* eslint-disable @typescript-eslint/no-explicit-any */

const NAV = [
  { to: "/", label: "Dashboard", icon: Gauge, end: true },
  { to: "/requests/new", label: "New request", icon: PlusCircle },
  { to: "/workflow", label: "Workflow", icon: KanbanSquare },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck },
  { to: "/prds", label: "PRDs", icon: FileText },
  { to: "/tasks", label: "Engineering tasks", icon: CheckSquare },
  { to: "/knowledge", label: "Knowledge base", icon: BookOpen },
  { to: "/audit", label: "Audit log", icon: ScrollText, perm: "audit.view" },
  { to: "/admin", label: "Admin & settings", icon: Settings },
];

export default function Layout() {
  const { user, logout, can } = useAuth();
  const navigate = useNavigate();
  const [notes, setNotes] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [llm, setLlm] = useState<any>(null);

  useEffect(() => {
    const load = () => api("/api/notifications").then(setNotes).catch(() => undefined);
    load();
    api("/api/health").then((h) => setLlm(h.llm)).catch(() => undefined);
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, []);
  const unread = notes.filter((n) => !n.read).length;

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 flex-col bg-slate-900 text-slate-300 md:flex">
        <Link to="/" className="flex items-center gap-2 px-5 py-5 text-white">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600"><Bot className="h-5 w-5" /></span>
          <span><span className="block text-sm font-semibold">ResolveAI</span><span className="block text-[11px] text-slate-400">Product & Engineering Agent</span></span>
        </Link>
        <nav className="flex-1 space-y-0.5 px-3">
          {NAV.filter((n) => !n.perm || can(n.perm)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${isActive ? "bg-slate-800 text-white" : "hover:bg-slate-800/60 hover:text-white"}`}>
              <n.icon className="h-4 w-4" />{n.label}
            </NavLink>
          ))}
        </nav>
        {llm && (
          <div className="m-3 rounded-lg bg-slate-800 p-3 text-[11px] leading-4">
            <div className="font-semibold text-slate-200">AI engine</div>
            <div>{llm.mock ? "Deterministic offline policy (no LLM key)" : `${llm.provider} · ${llm.model}`}</div>
          </div>
        )}
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3">
          <div className="flex items-center gap-2 text-sm text-slate-500 md:hidden"><ClipboardList className="h-4 w-4" />ResolveAI</div>
          <div className="hidden text-sm text-slate-500 md:block">Describe a problem; the agent gathers context, investigates and follows it through.</div>
          <div className="flex items-center gap-4">
            <div className="relative">
              <button aria-label="Notifications" className="relative rounded-full p-1.5 hover:bg-slate-100" onClick={() => { setOpen(!open); if (!open && unread) api("/api/notifications/read", { body: {} }); }}>
                <Bell className="h-5 w-5 text-slate-600" />
                {unread > 0 && <span className="absolute -right-0.5 -top-0.5 rounded-full bg-red-500 px-1.5 text-[10px] font-semibold text-white">{unread}</span>}
              </button>
              {open && (
                <div className="absolute right-0 z-20 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-2 shadow-lg">
                  {notes.length === 0 && <div className="p-3 text-sm text-slate-500">No notifications</div>}
                  {notes.slice(0, 8).map((n) => (
                    <button key={n.id} className="block w-full rounded-lg p-2 text-left text-sm hover:bg-slate-50"
                      onClick={() => { setOpen(false); if (n.request_id) navigate(`/requests/${n.request_id}`); }}>
                      <div className="text-slate-800">{n.message}</div><div className="text-xs text-slate-400">{timeAgo(n.created_at)}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="text-right text-sm">
              <div className="font-medium text-slate-900">{user?.name}</div>
              <div className="text-xs text-slate-500"><span className="capitalize">{user?.role}</span> · {user?.title}</div>
            </div>
            <button className="btn-secondary" onClick={() => { logout(); navigate("/login"); }}><LogOut className="h-4 w-4" />Sign out</button>
          </div>
        </header>
        <main className="flex-1 p-6"><Outlet /></main>
      </div>
    </div>
  );
}
