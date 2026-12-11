import { Check, Clock3, X } from "lucide-react";
import { dateShort, time } from "../format";
import type { Refund, TrackStep, Transfer } from "../types";

type ShownStep = Omit<TrackStep, "state" | "ts"> & { state: TrackStep["state"] | "upcoming"; ts: string | null };

/** Recorded refund steps plus the ones still to come, so the customer sees the whole road ahead. */
export function refundSteps(r: Refund): ShownStep[] {
  const upcoming: ShownStep[] = [];
  const next = (stage: string, label: string) => upcoming.push({ stage, label, state: "upcoming", ts: null, detail: null });
  if (r.status === "REQUESTED") next("INITIATED", "NovaBank approves the refund");
  if (r.status === "REQUESTED") next("PROCESSING", "Processing with core banking");
  if (r.status === "REQUESTED" || r.status === "PROCESSING") next("CREDITED", "Money back in your account");
  return [...r.timeline, ...upcoming];
}

export const TRANSFER_STATUS: Record<Transfer["status"], { label: string; tone: "good" | "bad" | "wait" }> = {
  SUCCESS: { label: "Completed", tone: "good" },
  REVERSED: { label: "Failed · refunded", tone: "good" },
  FAILED: { label: "Failed", tone: "bad" },
  DECLINED: { label: "Declined", tone: "bad" },
  PENDING: { label: "Processing", tone: "wait" },
  INITIATED: { label: "Processing", tone: "wait" },
  DEBITED: { label: "Processing", tone: "wait" },
};

export const REFUND_STATUS: Record<Refund["status"], { label: string; tone: "good" | "bad" | "wait" }> = {
  REQUESTED: { label: "Refund requested", tone: "wait" },
  PROCESSING: { label: "Refund processing", tone: "wait" },
  CREDITED: { label: "Refunded", tone: "good" },
  REJECTED: { label: "Refund not approved", tone: "bad" },
};

const sameDay = (ts: string) => new Date(ts).toDateString() === new Date().toDateString();
const when = (ts: string) => (sameDay(ts) ? time(ts) : `${dateShort(ts)} · ${time(ts)}`);

const THEME = {
  light: {
    done: "bg-emerald-500 text-white", failed: "bg-rose-500 text-white", pending: "bg-amber-400 text-white",
    upcoming: "bg-white ring-2 ring-slate-200", line: "bg-slate-200", label: "text-slate-800", muted: "text-slate-400",
    detail: "text-slate-500", failedLabel: "text-rose-600",
  },
  dark: {
    done: "bg-emerald-500 text-slate-950", failed: "bg-rose-500 text-white", pending: "bg-amber-400 text-slate-950",
    upcoming: "bg-transparent ring-2 ring-white/15", line: "bg-white/10", label: "text-slate-200", muted: "text-slate-500",
    detail: "text-slate-400", failedLabel: "text-rose-300",
  },
};

export function Tracker({ steps, theme = "light" }: { steps: ShownStep[]; theme?: "light" | "dark" }) {
  const c = THEME[theme];
  return (
    <ol className="relative">
      {steps.map((s, i) => (
        <li key={`${s.stage}-${i}`} className="relative flex gap-3 pb-3 last:pb-0">
          {i < steps.length - 1 && <span className={`absolute left-[9px] top-5 h-[calc(100%-16px)] w-0.5 ${c.line}`} />}
          <span className={`relative z-10 mt-0.5 grid size-5 shrink-0 place-items-center rounded-full ${c[s.state]}`}>
            {s.state === "done" && <Check size={12} strokeWidth={3} />}
            {s.state === "failed" && <X size={12} strokeWidth={3} />}
            {s.state === "pending" && <Clock3 size={11} strokeWidth={3} className="animate-pulse" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className={`text-[12.5px] font-medium leading-snug ${s.state === "upcoming" ? c.muted : s.state === "failed" ? c.failedLabel : c.label}`}>
                {s.label}
              </span>
              {s.ts && <span className={`shrink-0 text-[10.5px] tabular ${c.muted}`}>{when(s.ts)}</span>}
            </div>
            {s.detail && <div className={`text-[11px] leading-snug ${c.detail}`}>{s.detail}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}
