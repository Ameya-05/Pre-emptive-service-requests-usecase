import { Building2 } from "lucide-react";
import { ago, inr } from "../format";
import type { Snapshot, StaffRole, Ticket } from "../types";
import { RoleSwitch, STAFF_NAME, TicketCard, visibleTickets } from "./SidePanels";

const sum = (ts: Ticket[]) => ts.reduce((a, t) => a + (t.refund?.amount ?? 0), 0);

/** Full-width bank operations view: staff queue or manager approvals, with a refund tracker on every ticket. */
export default function BankOps({ snap, role, setRole }: { snap: Snapshot; role: StaffRole; setRole: (r: StaffRole) => void }) {
  const threshold = snap.demo.refund_manager_threshold;
  const tickets = [...visibleTickets(snap, role)].sort((a, b) =>
    Number(b.status === "OPEN") - Number(a.status === "OPEN") || b.created_at.localeCompare(a.created_at));
  const by = (status: string, level?: StaffRole) =>
    snap.tickets.filter((t) => t.refund?.status === status && (!level || t.refund.approval_level === level));
  const oldestOpen = tickets.filter((t) => t.status === "OPEN").map((t) => t.created_at).sort()[0];

  const tiles = role === "manager"
    ? [
        { label: "Awaiting your approval", value: by("REQUESTED", "manager").length.toString(), note: `refunds above ${inr(threshold)}` },
        { label: "Amount awaiting approval", value: inr(sum(by("REQUESTED", "manager"))), note: "not yet returned to customers" },
        { label: "Approved by you", value: snap.tickets.filter((t) => t.refund?.initiated_role === "manager").length.toString(), note: "processing or credited" },
        { label: "Rejected", value: by("REJECTED").length.toString(), note: "customer told the reason" },
      ]
    : [
        { label: "Refunds to initiate", value: by("REQUESTED", "staff").length.toString(), note: `up to ${inr(threshold)} · any staff` },
        { label: "Waiting for manager", value: by("REQUESTED", "manager").length.toString(), note: `above ${inr(threshold)}` },
        { label: "Processing", value: by("PROCESSING").length.toString(), note: "sent to core banking" },
        { label: "Refunded", value: inr(sum(by("CREDITED"))), note: `${by("CREDITED").length} refunds credited` },
      ];

  return (
    <main className="mx-auto w-full max-w-6xl flex-1 p-4 sm:p-6">
      <div className="flex flex-wrap items-center gap-3">
        <div className="grid size-9 place-items-center rounded-lg bg-sky-500/15 text-sky-300"><Building2 size={18} /></div>
        <div className="min-w-0 flex-1">
          <h1 className="text-[17px] font-bold">{role === "manager" ? "Refund approvals" : "Service tickets"}</h1>
          <p className="text-[12px] text-slate-400">
            Signed in as {STAFF_NAME[role]} ·{" "}
            {role === "manager"
              ? `you see refunds above ${inr(threshold)} and can approve or reject them`
              : `you can initiate refunds up to ${inr(threshold)}; larger ones go to the branch manager`}
          </p>
        </div>
        <RoleSwitch role={role} setRole={setRole} />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
        {tiles.map((t) => (
          <div key={t.label} className="rounded-xl border border-white/10 bg-ink-900/80 p-3">
            <div className="text-[11px] text-slate-400">{t.label}</div>
            <div className="mt-0.5 text-[20px] font-bold tabular">{t.value}</div>
            <div className="text-[10.5px] text-slate-500">{t.note}</div>
          </div>
        ))}
        <div className="rounded-xl border border-white/10 bg-ink-900/80 p-3">
          <div className="text-[11px] text-slate-400">Oldest open ticket</div>
          <div className="mt-0.5 text-[20px] font-bold tabular">{oldestOpen ? ago(oldestOpen) : "—"}</div>
          <div className="text-[10.5px] text-slate-500">customer promised 3–5 working days</div>
        </div>
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-2">
        {tickets.length === 0 && (
          <div className="rounded-xl border border-white/10 p-6 text-[12.5px] text-slate-400 lg:col-span-2">
            {role === "manager"
              ? `No refunds above ${inr(threshold)} yet. Try a failed transfer of more than ${inr(threshold)} from the phone.`
              : "No tickets yet. Tickets appear here when the AI verifies a failed or duplicate transaction."}
          </div>
        )}
        {tickets.map((t) => <TicketCard key={t.id} t={t} role={role} threshold={threshold} />)}
      </div>
    </main>
  );
}
