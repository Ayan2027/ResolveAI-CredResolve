// Thin API client. The token is kept in localStorage (demo auth).
/* eslint-disable @typescript-eslint/no-explicit-any */
export type Json = any;

export interface User { id: number; email: string; name: string; title: string; role: string; active?: boolean }

export interface RequestSummary {
  id: number; key: string; title: string; description: string; status: string; category: string | null;
  category_label: string | null; confidence: number | null; priority: string; requester: User;
  owner: { name: string; role: string; id?: number }; pending_actions: string[]; blockers: string[];
  created_at: string; updated_at: string; resolved_at: string | null; phase?: string | null; duplicate_of_id?: number | null;
}

const TOKEN_KEY = "resolveai.token";
export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t: string | null) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* storage unavailable */ } },
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

const BASE = (import.meta as any).env?.VITE_API_URL || "";

export async function api<T = Json>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = tokenStore.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${BASE}${path}`, {
    method: options.method || (options.body !== undefined ? "POST" : "GET"),
    headers, body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  if (res.status === 401 && !path.startsWith("/api/auth/login")) {
    tokenStore.set(null);
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) window.location.href = "/login";
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const detail = data?.detail;
    throw new ApiError(res.status, typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: any) => d.msg).join("; ") : `Request failed (${res.status})`);
  }
  return data as T;
}

export const STATUS_LABELS: Record<string, string> = {
  open: "Open", waiting_for_information: "Waiting for information", under_investigation: "Under investigation",
  waiting_for_approval: "Waiting for approval", in_progress: "In progress", testing: "Testing", resolved: "Resolved",
  escalated: "Escalated", closed: "Closed",
};
export const STATUSES = Object.keys(STATUS_LABELS);
export const CATEGORY_LABELS: Record<string, string> = {
  bug: "Bug", new_feature: "New Feature", enhancement: "Feature Enhancement",
  config_operational: "Configuration / Operational", duplicate: "Duplicate Request",
};
