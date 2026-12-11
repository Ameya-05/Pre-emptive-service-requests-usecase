import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, ArrowDownLeft, ArrowUpRight, BookOpen, CheckCircle2, Headset, Loader2, RotateCcw, ShieldCheck, UserRound, XCircle } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../api";
import { inr, time } from "../format";
import type { LedgerEntry, Snapshot, StaffRole, Ticket } from "../types";
import { refundSteps, Tracker } from "./Tracker";

/** Demo identities behind the Staff / Manager switch (no login in the demo). */
export const STAFF_NAME: Record<StaffRole, string> = { staff: "Ravi Kumar (Ops staff)", manager: "Anita Desai (Branch manager)" };

/** Managers see only refunds above the threshold; staff see every ticket (manager-level ones read-only). */
export const visibleTickets = (snap: Snapshot, role: StaffRole) =>
  role === "manager" ? snap.tickets.filter((t) => t.approval_level === "manager") : snap.tickets;

export function RoleSwitch({ role, setRole }: { role: StaffRole; setRole: (r: StaffRole) => void }) {
  return (
    <div className="flex rounded-lg bg-white/5 p-0.5 ring-1 ring-white/10" role="radiogroup" aria-label="View as">
      {(["staff", "manager"] as const).map((r) => (
        <button key={r} role="radio" aria-checked={role === r} onClick={() => setRole(r)}
          className={`rounded-md px-2 py-0.5 text-[10.5px] font-semibold transition ${role === r ? "bg-sky-500 text-slate-950" : "text-slate-400 hover:text-slate-200"}`}>
          {r === "staff" ? "Staff" : "Manager"}
        </button>
      ))}
    </div>
  );
}

function Panel({ title, icon, right, children, className = "" }: { title: string; icon: React.ReactNode; right?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={`flex min-h-0 flex-col rounded-2xl border border-white/10 bg-ink-900/80 ${className}`}>
      <header className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5">
        <span className="text-sky-400">{icon}</span>
        <h2 className="text-[13.5px] font-semibold">{title}</h2>
        <div className="ml-auto">{right}</div>
      </header>
      {children}
    </section>
  );
}

export function ReceiverPanel({ snap }: { snap: Snapshot }) {
  const r = snap.receiver;
  const today = new Date().toDateString();
  const credits = r.credits.filter((c) => new Date(c.ts).toDateString() === today);
  return (
    <Panel title="Receiver · beneficiary bank" icon={<UserRound size={16} />}
      right={<span className="rounded-full bg-white/5 px-2 py-0.5 text-[10.5px] text-slate-400 ring-1 ring-white/10">{r.bank}</span>}>
      <div className="px-4 py-3">
        <div className="flex items-baseline justify-between">
          <div>
            <div className="text-[13px] font-semibold">{r.name}</div>
            <div className="text-[11px] text-slate-500">{r.bank} · {r.account}</div>
          </div>
          <motion.div key={r.balance} initial={{ color: "#6ee7b7", scale: 1.08 }} animate={{ color: "#e6e9f2", scale: 1 }} transition={{ duration: 1.2 }}
            className="text-xl font-bold tabular">{inr(r.balance)}</motion.div>
        </div>
        <div className="mt-2 space-y-1">
          {credits.length === 0 && <div className="text-[11.5px] text-slate-500">No credits received today</div>}
          <AnimatePresence initial={false}>
            {credits.slice(0, 3).map((c) => (
              <motion.div key={c.id} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}
                className="flex items-center gap-2 rounded-lg bg-emerald-500/5 px-2.5 py-1.5 text-[11.5px] ring-1 ring-emerald-400/20">
                <ArrowDownLeft size={13} className="text-emerald-400" />
                <span className="text-slate-300">{c.description}</span>
                <span className="ml-auto font-semibold text-emerald-300 tabular">+{inr(c.amount)}</span>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>
    </Panel>
  );
}

export function LedgerPanel({ snap }: { snap: Snapshot }) {
  const today = new Date().toDateString();
  const rows = snap.ledger.filter((e) => new Date(e.ts).toDateString() === today);
  const rrnCount = new Map<string, number>();
  rows.filter((e) => e.type === "DEBIT" && e.rrn).forEach((e) => rrnCount.set(e.rrn!, (rrnCount.get(e.rrn!) ?? 0) + 1));
  return (
    <Panel title="Live ledger · Priya (core banking)" icon={<BookOpen size={16} />} className="max-h-[340px] 2xl:max-h-none 2xl:flex-1"
      right={<span className="text-[11px] text-slate-400">Balance <b className="text-slate-100 tabular">{inr(snap.account.balance)}</b></span>}>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {rows.length === 0 && <div className="px-2 py-3 text-[11.5px] text-slate-500">Today’s entries appear here in real time.</div>}
        <AnimatePresence initial={false}>
          {rows.map((e) => <LedgerRow key={e.id} e={e} duplicate={e.type === "DEBIT" && (rrnCount.get(e.rrn ?? "") ?? 0) > 1} />)}
        </AnimatePresence>
      </div>
    </Panel>
  );
}

function LedgerRow({ e, duplicate }: { e: LedgerEntry; duplicate: boolean }) {
  const reversal = e.category === "reversal";
  return (
    <motion.div layout initial={{ opacity: 0, backgroundColor: "rgba(56,189,248,0.15)" }} animate={{ opacity: 1, backgroundColor: "rgba(0,0,0,0)" }}
      transition={{ duration: 1.2 }}
      className={`flex items-center gap-2 rounded-lg px-2 py-1.5 text-[11.5px] ${duplicate ? "ring-1 ring-amber-400/40" : ""}`}>
      {reversal ? <RotateCcw size={13} className="text-emerald-400" /> : e.type === "CREDIT" ? <ArrowDownLeft size={13} className="text-emerald-400" /> : <ArrowUpRight size={13} className="text-slate-400" />}
      <div className="min-w-0 flex-1">
        <div className="truncate text-slate-200">{e.description}</div>
        <div className="font-mono text-[10px] text-slate-500">{time(e.ts)} · RRN {e.rrn ?? "—"}</div>
      </div>
      {duplicate && <span className="flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300"><AlertTriangle size={10} />Same RRN</span>}
      {reversal && <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">Reversal</span>}
      <span className={`w-20 text-right font-semibold tabular ${e.type === "CREDIT" ? "text-emerald-300" : "text-slate-200"}`}>{e.type === "CREDIT" ? "+" : "−"}{inr(e.amount)}</span>
    </motion.div>
  );
}

export function TicketBoard({ snap, role, setRole }: { snap: Snapshot; role: StaffRole; setRole: (r: StaffRole) => void }) {
  const tickets = visibleTickets(snap, role);
  const open = tickets.filter((t) => t.status === "OPEN").length;
  const threshold = snap.demo.refund_manager_threshold;
  return (
    <Panel title={role === "manager" ? "Refund approvals · manager" : "Service tickets · bank staff"} icon={<Headset size={16} />}
      className="max-h-[340px] 2xl:max-h-none 2xl:flex-1"
      right={
        <div className="flex items-center gap-1.5">
          <span className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ring-1 ${open ? "bg-rose-500/15 text-rose-300 ring-rose-400/30" : "bg-white/5 text-slate-400 ring-white/10"}`}>{open} open</span>
          <RoleSwitch role={role} setRole={setRole} />
        </div>
      }>
      <div className="scroll-thin min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
        {tickets.length === 0 && (
          <div className="text-[11.5px] text-slate-500">
            {role === "manager"
              ? `Refunds above ${inr(threshold)} come here for your approval. You can approve or reject them with a reason.`
              : `A ticket is raised only when a transaction fails. The AI verifies the failure and raises the ticket with the full
                 transaction record; it never moves money. Any staff member can initiate refunds up to ${inr(threshold)};
                 larger refunds need the branch manager.`}
          </div>
        )}
        {tickets.map((t) => <TicketCard key={t.id} t={t} role={role} threshold={threshold} />)}
      </div>
    </Panel>
  );
}

function ticketBadge(t: Ticket) {
  const r = t.refund;
  if (t.status === "REJECTED") return { text: "REJECTED by manager", cls: "bg-slate-500/20 text-slate-300 ring-slate-400/30" };
  if (t.status === "RESOLVED") return { text: r?.status === "CREDITED" ? "REFUNDED" : "CLOSED", cls: "bg-emerald-500/15 text-emerald-300 ring-emerald-400/30" };
  if (r?.status === "PROCESSING") return { text: "REFUND PROCESSING", cls: "bg-sky-500/15 text-sky-300 ring-sky-400/30" };
  if (r?.approval_level === "manager") return { text: "AWAITING MANAGER APPROVAL", cls: "bg-violet-500/15 text-violet-300 ring-violet-400/30" };
  return t.refund_request
    ? { text: "OPEN · refund to initiate", cls: "bg-amber-500/15 text-amber-300 ring-amber-400/30" }
    : { text: "OPEN · specialist review", cls: "bg-rose-500/15 text-rose-300 ring-rose-400/30" };
}

export function TicketCard({ t, role, threshold }: { t: Ticket; role: StaffRole; threshold: number }) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(t.status === "OPEN");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const closed = t.status !== "OPEN";
  const tx = t.transaction;
  const r = t.refund;
  const badge = ticketBadge(t);
  const canInitiate = r?.status === "REQUESTED" && (r.approval_level === "staff" || role === "manager");
  const canReject = r?.status === "REQUESTED" && role === "manager";
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await fn(); setRejecting(false); } catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong"); } finally { setBusy(false); }
  };
  const border = t.status === "REJECTED" ? "border-white/10 bg-white/[0.02]" : closed ? "border-emerald-400/20 bg-emerald-500/5"
    : r?.approval_level === "manager" ? "border-violet-400/30 bg-violet-500/5" : "border-rose-400/30 bg-rose-500/5";
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className={`rounded-xl border p-3 text-[12px] ${border}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${t.priority === "P1" ? "bg-rose-500 text-white" : "bg-amber-400 text-slate-900"}`}>{t.priority}</span>
        <span className="font-mono text-[11px] text-slate-300">{t.id}</span>
        <span className="text-[11px] text-slate-400">{t.category}</span>
        <span className={`ml-auto rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ${badge.cls}`}>{badge.text}</span>
      </div>
      <div className="mt-1.5 font-semibold text-slate-100">{t.title}</div>

      {tx && (
        <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 rounded-lg bg-black/25 p-2.5 text-[11px] ring-1 ring-white/5">
          <Field k="Amount" v={inr(tx.amount)} />
          <Field k="Txn ID" v={tx.transfer_id} mono />
          <Field k="RRN" v={tx.rrn} mono />
          <Field k="Mode" v={`${tx.mode} · ${tx.channel.replace("_", " ")}`} />
          <Field k="From" v={`${tx.customer} · ${tx.from_account}`} wide />
          <Field k="To" v={`${tx.beneficiary} · ${tx.beneficiary_bank} ${tx.beneficiary_account} (${tx.beneficiary_ifsc})`} wide />
          <Field k="Debited" v={`${inr(tx.total_debited)} (${tx.debits.length}×)`} warn={tx.debits.length > 1} />
          <Field k="Beneficiary credited" v={tx.beneficiary_credits.length ? `${tx.beneficiary_credits.length}×` : "No"} warn={!tx.beneficiary_credits.length} />
          <Field k="Refunded" v={tx.total_refunded ? `${inr(tx.total_refunded)} · ${t.refund_ref ?? ""}` : "—"} good={tx.total_refunded > 0} />
          <Field k="Still owed to customer" v={inr(tx.excess_debit_outstanding)} warn={tx.excess_debit_outstanding > 0} good={tx.excess_debit_outstanding === 0} />
          <Field k="Initiated" v={`${new Date(tx.initiated_at).toLocaleDateString("en-IN")} ${time(tx.initiated_at)}`} />
          <Field k="Txn status" v={tx.status} />
          {r && <Field k="Refund approval" wide v={r.approval_level === "manager"
            ? `Branch manager – above ${inr(threshold)}` : `Any bank staff – up to ${inr(threshold)}`} />}
          {t.refund_error && <Field k="Refund error" v={t.refund_error} wide warn />}
        </div>
      )}

      {r && (
        <div className="mt-2 rounded-lg bg-black/25 p-2.5 ring-1 ring-white/5">
          <div className="mb-2 flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wide text-slate-500">
            <span>Refund tracker · what the customer sees</span>
            {(r.status === "REQUESTED" || r.status === "PROCESSING") && <span className="normal-case tracking-normal">due {new Date(r.expected_by).toLocaleDateString("en-IN", { day: "2-digit", month: "short" })}</span>}
          </div>
          <Tracker steps={refundSteps(r)} theme="dark" />
        </div>
      )}

      <button onClick={() => setOpen(!open)} className="mt-2 text-[11px] font-medium text-sky-300 hover:text-sky-200">
        {open ? "Hide" : "Show"} AI summary &amp; bank timeline ({t.timeline.length} events)
      </button>
      {open && (
        <div className="mt-1.5 space-y-2">
          <p className="leading-relaxed text-slate-300">{t.summary}</p>
          {t.requires_human && t.next_steps.length > 0 && (
            <ol className="list-decimal space-y-0.5 pl-4 text-[11.5px] text-slate-400">{t.next_steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
          )}
          <ol className="space-y-1 border-l border-white/10 pl-3">
            {t.timeline.map((e, i) => (
              <li key={i} className="text-[11px]">
                <span className="font-mono text-slate-500">{time(e.ts)}</span> <span className="font-semibold text-slate-300">{e.actor}:</span>{" "}
                <span className="text-slate-400">{e.event}</span>
              </li>
            ))}
          </ol>
          <div className="text-[10.5px] text-slate-500">AI verdict {t.ai_verdict} · {Math.round(t.ai_confidence * 100)}% · summary {t.engine === "groq" ? "written by AI" : "generated from transaction record"}</div>
        </div>
      )}

      {!closed && (
        <div className="mt-2.5 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            {canInitiate && (
              <button disabled={busy} onClick={() => run(() => api.initiateRefund(t.id, role, STAFF_NAME[role]))}
                className="flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-[11.5px] font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-60">
                {busy ? <Loader2 size={13} className="animate-spin" /> : role === "manager" ? <ShieldCheck size={13} /> : <CheckCircle2 size={13} />}
                {role === "manager" ? "Approve & initiate refund" : "Initiate refund"}
              </button>
            )}
            {canReject && !rejecting && (
              <button disabled={busy} onClick={() => setRejecting(true)}
                className="flex items-center gap-1.5 rounded-lg bg-white/5 px-3 py-1.5 text-[11.5px] font-semibold text-rose-300 ring-1 ring-rose-400/30 hover:bg-rose-500/10 disabled:opacity-60">
                <XCircle size={13} />Reject
              </button>
            )}
            {!r && (
              <button disabled={busy} onClick={() => run(() => api.closeTicket(t.id, role, STAFF_NAME[role]))}
                className="flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-[11.5px] font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-60">
                {busy ? <Loader2 size={13} className="animate-spin" /> : <CheckCircle2 size={13} />}Close ticket
              </button>
            )}
            {r?.status === "PROCESSING" && (
              <span className="flex items-center gap-1.5 text-[11px] text-sky-300"><Loader2 size={12} className="animate-spin" />
                Initiated by {r.initiated_by} · processing with core banking…</span>
            )}
            {r?.status === "REQUESTED" && !canInitiate && (
              <span className="text-[11px] text-violet-300">Waiting for branch manager approval (refund above {inr(threshold)}).</span>
            )}
          </div>
          {rejecting && (
            <form className="space-y-1.5" onSubmit={(e) => { e.preventDefault(); run(() => api.rejectRefund(t.id, role, STAFF_NAME[role], reason)); }}>
              <label htmlFor={`reason-${t.id}`} className="text-[11px] text-slate-400">Reason for rejection (sent to the customer)</label>
              <textarea id={`reason-${t.id}`} value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={140} autoFocus
                placeholder="e.g. Beneficiary bank confirmed the amount was credited"
                className="w-full rounded-lg bg-black/30 p-2 text-[11.5px] text-slate-100 ring-1 ring-white/10 placeholder:text-slate-600 focus:outline-none focus:ring-rose-400/50" />
              <div className="flex gap-2">
                <button type="submit" disabled={busy || reason.trim().length < 5}
                  className="rounded-lg bg-rose-500 px-3 py-1.5 text-[11.5px] font-semibold text-white hover:bg-rose-400 disabled:opacity-50">
                  {busy ? "Rejecting…" : "Confirm rejection"}
                </button>
                <button type="button" onClick={() => { setRejecting(false); setErr(null); }} className="px-2 text-[11.5px] text-slate-400 hover:text-slate-200">Cancel</button>
              </div>
            </form>
          )}
          {err && <div role="alert" className="text-[11px] text-rose-300">{err}</div>}
        </div>
      )}
      {closed && (
        <div className={`mt-2 text-[11px] ${t.status === "REJECTED" ? "text-slate-300" : "text-emerald-300"}`}>
          {t.status === "REJECTED" ? "✕" : "✓"} {t.resolution} · by {t.resolved_by}. Customer notified with ref {t.id}.
        </div>
      )}
    </motion.div>
  );
}

function Field({ k, v, mono, wide, warn, good }: { k: string; v: string; mono?: boolean; wide?: boolean; warn?: boolean; good?: boolean }) {
  return (
    <div className={wide ? "col-span-2" : ""}>
      <span className="text-slate-500">{k}: </span>
      <span className={`${mono ? "font-mono" : ""} ${warn ? "text-amber-300" : good ? "text-emerald-300" : "text-slate-200"}`}>{v}</span>
    </div>
  );
}
