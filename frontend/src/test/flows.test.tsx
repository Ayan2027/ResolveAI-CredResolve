import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { ApprovalItem } from "../components/Approvals";
import { Markdown } from "../components/ui";
import Conversation from "../pages/Conversation";
import Login from "../pages/Login";

type Handler = (url: string, init?: RequestInit) => unknown;

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const body = handler(url, init);
    return { ok: true, status: 200, text: async () => JSON.stringify(body) } as Response;
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe("login", () => {
  it("lists demo users and signs in as one", async () => {
    const fetchFn = mockFetch((url) => {
      if (url.endsWith("/api/auth/demo-users")) return [{ id: 2, email: "engineer@resolveai.dev", name: "Neha Kapoor", title: "Engineer", role: "engineer" }];
      if (url.endsWith("/api/auth/login")) return { token: "t", user: { id: 2, name: "Neha Kapoor", role: "engineer", email: "e", title: "" }, permissions: [] };
      return {};
    });
    render(<MemoryRouter><AuthProvider><Login /></AuthProvider></MemoryRouter>);
    fireEvent.click(await screen.findByText("Neha Kapoor"));
    await waitFor(() => expect(fetchFn).toHaveBeenCalledWith("/api/auth/login", expect.objectContaining({ method: "POST" })));
    const call = fetchFn.mock.calls.find((c) => String(c[0]).endsWith("/api/auth/login"))!;
    expect(JSON.parse(String(call[1]!.body))).toEqual({ email: "engineer@resolveai.dev", password: "demo1234" });
    expect(localStorage.getItem("resolveai.token")).toBe("t");
  });
});

const baseRequest = {
  id: 7, key: "RQ-0007", title: "Dashboard wrong", description: "x", status: "waiting_for_information", category: "bug",
  confidence: 0.7, requester: { id: 3, name: "Rohan" }, owner: { name: "ResolveAI agent", role: "agent" }, pending_actions: [], blockers: [],
  context: { profile: "data_mismatch", slots: { component: { value: "dashboard" } }, unknown: [], contradictions: [] },
  messages: [{ id: 1, role: "assistant", content: "**Q1.** Which date range?", meta: { type: "question" }, created_at: new Date().toISOString() }],
};

describe("conversation", () => {
  it("sends an answer and renders the agent's reply and new facts", async () => {
    const fetchFn = mockFetch((_url, init) => {
      if (init?.method === "POST") {
        return { ...baseRequest, context: { ...baseRequest.context, slots: { ...baseRequest.context.slots, date_range: { value: { from: "2026-12-01", to: "2026-12-07" } } } },
          messages: [...baseRequest.messages, { id: 2, role: "user", content: "1-7 Dec", meta: {}, author: { name: "Rohan" }, created_at: new Date().toISOString() },
            { id: 3, role: "assistant", content: "Noted: Date range", meta: { type: "question" }, created_at: new Date().toISOString() }] };
      }
      return baseRequest;
    });
    render(<MemoryRouter initialEntries={["/requests/7/conversation"]}><Routes><Route path="/requests/:id/conversation" element={<Conversation />} /></Routes></MemoryRouter>);
    const box = await screen.findByPlaceholderText(/Answer the questions/);
    fireEvent.change(box, { target: { value: "1-7 Dec" } });
    fireEvent.click(screen.getByRole("button", { name: /Send/ }));
    expect(await screen.findByText("Noted: Date range")).toBeInTheDocument();
    expect(screen.getByText("2026-12-01 → 2026-12-07")).toBeInTheDocument();
    expect(fetchFn).toHaveBeenCalledWith("/api/requests/7/messages", expect.objectContaining({ body: JSON.stringify({ content: "1-7 Dec" }) }));
  });
});

describe("approvals", () => {
  it("does not offer approve/reject to a role that cannot decide", async () => {
    mockFetch((url) => (url.endsWith("/api/auth/me") ? { user: { id: 3, name: "Rohan", role: "business", email: "o", title: "" }, permissions: [] } : {}));
    localStorage.setItem("resolveai.token", "t");
    const a = { id: 1, kind: "sandbox_patch", title: "Authorise sandbox patch", summary: "", required_roles: ["engineer", "admin"], status: "pending", requested_by: "agent", payload: {}, created_at: new Date().toISOString() };
    render(<MemoryRouter><AuthProvider><ApprovalItem a={a} onDone={() => undefined} /></AuthProvider></MemoryRouter>);
    expect(await screen.findByText(/cannot decide this/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });
});

describe("markdown", () => {
  it("renders bold and lists without injecting HTML", () => {
    render(<Markdown text={"**Root cause:** x\n- one\n- <img src=x onerror=alert(1)>"} />);
    expect(screen.getByText("Root cause:").tagName).toBe("STRONG");
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });
});
