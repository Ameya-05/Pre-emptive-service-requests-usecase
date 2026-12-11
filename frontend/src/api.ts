import type { Certificate, Draft, Snapshot, StaffRole, Ticket, Transfer } from "./types";

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function req<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.message || (typeof data.detail === "string" ? data.detail : msg);
    } catch { /* not JSON */ }
    throw new ApiError(msg, res.status);
  }
  return res.json();
}

export const uid = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`).replace(/-/g, "").slice(0, 20);

export const api = {
  // Defaults keep the UI alive if the backend is an older build (it would otherwise crash to a blank page).
  snapshot: () => req<Snapshot>("/api/snapshot").then((s) => ({
    ...s,
    backend_outdated: s.transfers === undefined,
    transfers: s.transfers ?? [],
    demo: { ...s.demo, refund_manager_threshold: s.demo.refund_manager_threshold ?? 50000 },
  })),
  transfer: (d: Draft, mpin: string, sessionId: string) =>
    req<Transfer>("/api/transfers", { ...d, mpin, session_id: sessionId, idempotency_key: uid() }),
  crash: (sessionId: string, screen: string, draft?: Draft) =>
    req("/api/telemetry/crash", { session_id: sessionId, screen, draft: draft ?? null }),
  raiseLimit: (newLimit: number, mpin: string) => req("/api/account/limit", { new_limit: newLimit, mpin }),
  markRead: (id: string) => req(`/api/notifications/${id}/read`, {}),
  certificate: (id: string) => req<Certificate>(`/api/certificates/${id}`),
  initiateRefund: (id: string, role: StaffRole, by: string) => req<Ticket>(`/api/tickets/${id}/refund/initiate`, { role, by }),
  rejectRefund: (id: string, role: StaffRole, by: string, reason: string) =>
    req<Ticket>(`/api/tickets/${id}/refund/reject`, { role, by, reason }),
  closeTicket: (id: string, role: StaffRole, by: string) => req<Ticket>(`/api/tickets/${id}/close`, { role, by }),
  setFault: (mode: string) => req("/api/demo/fault", { mode }),
  setLanguage: (language: "en" | "hi") => req("/api/demo/language", { language }),
  reset: () => req("/api/demo/reset", {}),
  quarterEnd: () => req("/api/demo/quarter-end", {}),
  llmCheck: () => req<Record<string, unknown>>("/api/demo/llm-check", {}),
};
