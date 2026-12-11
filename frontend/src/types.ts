export type Payee = {
  id: string; name: string; relation: string; bank: string; account_masked: string; ifsc: string; upi: string; initials: string;
};

export type LedgerEntry = {
  id: string; account_id: string; ts: string; type: "DEBIT" | "CREDIT"; amount: number; balance_after: number;
  description: string; rrn: string | null; transfer_id: string | null; category: string;
};

export type Draft = { payee_id: string; amount: number; note: string; mode: string };

export type NotificationAction =
  | { type: "RETRY_TRANSFER"; label: string; payload: { draft: Draft } }
  | { type: "RAISE_LIMIT"; label: string; payload: { new_limit: number; draft: Draft } }
  | { type: "VIEW_CERTIFICATE"; label: string; payload: { certificate_id: string } }
  | { type: "VIEW_HISTORY"; label: string; payload: { transfer_id: string } }
  | { type: "TRACK_TRANSFER"; label: string; payload: { transfer_id: string } };

/** One step of a customer-facing tracker (payment or refund). */
export type TrackStep = { ts: string; stage: string; label: string; state: "done" | "failed" | "pending"; detail: string | null };

export type StaffRole = "staff" | "manager";

export type Refund = {
  ticket_id: string; status: "REQUESTED" | "PROCESSING" | "CREDITED" | "REJECTED"; amount: number; approval_level: StaffRole;
  requested_at: string; expected_by: string; initiated_by: string | null; initiated_role: StaffRole | null; initiated_at: string | null;
  reversal_id: string | null; credited_at: string | null; rejected_by: string | null; rejected_reason: string | null;
  timeline: TrackStep[];
};

export type Notification = {
  id: string; customer_id: string; kind: string; ts: string; title_en: string; body_en: string; title_hi: string; body_hi: string;
  channels: string[]; action: NotificationAction | null; incident_id: string | null; read: boolean; engine: string;
};

export type ToolCall = { tool: string; args: Record<string, unknown>; result: string };

export type Verdict = {
  verdict: string; recommended_action: string; confidence: number; reasoning: string; evidence: string[];
  customer_facing_cause: string; engine: "groq" | "rules"; model?: string | null; tool_calls: ToolCall[];
  latency_ms: number; fallback_reason?: string | null; tokens?: number; llm_round_trips?: number; mode?: "agentic" | "evidence";
};

export type StepStatus = "pending" | "running" | "done" | "skipped" | "warning" | "failed";
export type Step = { status: StepStatus; summary: string | null; details: any; ms: number | null };
export type StepName = "detection" | "reasoning" | "action" | "escalation" | "notification";

export type Incident = {
  id: string; kind: string; title: string; customer_id: string | null; created_at: string; finished_at: string | null;
  status: "running" | "resolved" | "refund_pending" | "escalated" | "no_action" | "watching" | "error"; outcome: string | null;
  verdict: Verdict | null; ticket_id: string | null; notification_id: string | null;
  follow_ups: { ts: string; summary: string }[]; steps: Record<StepName, Step>; transfer_id?: string | null;
};

export type TicketTransaction = {
  transfer_id: string; rrn: string; mode: string; channel: string; amount: number; note: string; status: string;
  failure_reason: string | null; initiated_at: string; session_id: string; authorised_with_mpin: boolean;
  customer: string; customer_id: string; customer_phone: string; from_account: string; from_ifsc: string;
  beneficiary: string; beneficiary_bank: string; beneficiary_account: string; beneficiary_ifsc: string;
  debits: { ledger_id: string; amount: number; ts: string; rrn: string }[]; total_debited: number;
  beneficiary_credits: { ledger_id: string; amount: number; ts: string }[];
  refunds: { ledger_id: string; amount: number; ts: string; description: string }[]; total_refunded: number;
  excess_debit_outstanding: number;
};

export type Ticket = {
  id: string; category: string; priority: "P1" | "P2"; status: "OPEN" | "RESOLVED" | "REJECTED"; requires_human: boolean; refund_request: boolean;
  refund: Refund | null; approval_level: StaffRole;
  created_at: string; sla: string; customer_name: string; transfer_id: string | null; amount: number | null;
  incident_id: string; reason: string; engine: string; ai_verdict: string; ai_confidence: number; ai_reasoning: string;
  evidence: string[]; title: string; summary: string; next_steps: string[]; resolved_by: string | null;
  resolved_at: string | null; resolution: string | null; refund_ref: string | null; refund_error: string | null;
  transaction: TicketTransaction | null; timeline: { ts: string; actor: string; event: string }[];
};

export type Transfer = {
  id: string; status: "INITIATED" | "DEBITED" | "SUCCESS" | "FAILED" | "PENDING" | "DECLINED" | "REVERSED";
  amount: number; note: string; mode: string; rrn: string; payee_name: string; payee_bank: string; payee_account: string;
  decline_code: string | null; failure_reason: string | null; created_at: string;
  timeline: TrackStep[]; refund: Refund | null;
};

export type Metrics = {
  issues_detected: number; auto_resolved: number; refund_tickets: number; escalated: number; false_alarms_prevented: number; customers_notified: number;
  avg_seconds_to_notify: number | null; complaints_avoided: number; money_restored: number; penalty_avoided: number;
  estimated_savings: number; certificates_sent: number; tickets_raised: number; tickets_open: number;
  by_type: { type: string; count: number }[];
  outcomes: { label: string; count: number }[];
  assumptions: { cost_per_complaint: number; penalty_per_day: number; penalty_days_avoided: number };
};

export type LlmStatus = {
  mode: "groq" | "fallback"; model: string | null; reason: string | null; last_error: string | null; calls: number; failures?: number;
};

export type Snapshot = {
  bank: { name: string };
  customer: { id: string; name: string; phone: string };
  account: { balance: number; daily_limit: number; used_today: number; max_limit: number; number_masked: string; ifsc: string };
  payees: Payee[];
  ledger: LedgerEntry[];
  receiver: { name: string; bank: string; account: string; balance: number; credits: LedgerEntry[] };
  tickets: Ticket[];
  transfers: Transfer[];
  backend_outdated?: boolean; // set by the client when the backend predates the timeline/refund API
  incidents: Incident[];
  notifications: Notification[];
  activity: { ts: string; event: string; summary: string; result: string; flagged: boolean }[];
  metrics: Metrics;
  demo: { fault_mode: string; fault_modes: Record<string, string>; language: "en" | "hi"; llm: LlmStatus; mpin_hint: string; refund_manager_threshold: number };
};

export type Certificate = {
  id: string; customer_name: string; pan: string; quarter: string; deposit_id: string; deposit_type: string; principal: number;
  rate: number; interest: number; tds: number; net_interest: number; generated_at: string; bank: string; branch: string;
};
