import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, AlertOctagon, BellRing, Brain, Check, ChevronDown, CircleSlash, Cpu, Radar, ShieldCheck, Ticket, Wrench, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ago, time, titleCase } from "../format";
import type { Incident, LlmStatus, Snapshot, Step, StepName } from "../types";

const STEP_META: Record<StepName, { label: string; icon: React.ReactNode; sub: string }> = {
  detection: { label: "Detection", icon: <Radar size={17} />, sub: "Rules on live stream" },
  reasoning: { label: "Reasoning", icon: <Brain size={17} />, sub: "AI investigates" },
  action: { label: "Action", icon: <Wrench size={17} />, sub: "Rules approve & act" },
  escalation: { label: "Ticket", icon: <Ticket size={17} />, sub: "Only on failure" },
  notification: { label: "Notification", icon: <BellRing size={17} />, sub: "Proactive message" },
};
const ORDER: StepName[] = ["detection", "reasoning", "action", "escalation", "notification"];

const STATUS_STYLE: Record<string, string> = {
  pending: "border-white/10 bg-white/[0.03] text-slate-500",
  running: "border-sky-400/70 bg-sky-400/10 text-sky-300 pulse-ring",
  done: "border-emerald-400/60 bg-emerald-400/10 text-emerald-300",
  skipped: "border-white/10 bg-white/[0.02] text-slate-600",
  warning: "border-amber-400/60 bg-amber-400/10 text-amber-300",
  failed: "border-rose-400/70 bg-rose-500/10 text-rose-300",
};

const OUTCOME: Record<string, { label: string; cls: string }> = {
  running: { label: "Running", cls: "bg-sky-500/15 text-sky-300 ring-sky-400/30" },
  resolved: { label: "Resolved", cls: "bg-emerald-500/15 text-emerald-300 ring-emerald-400/30" },
  refund_pending: { label: "Refund ticket raised", cls: "bg-amber-500/15 text-amber-300 ring-amber-400/30" },
  watching: { label: "Watching", cls: "bg-amber-500/15 text-amber-300 ring-amber-400/30" },
  escalated: { label: "Escalated", cls: "bg-rose-500/15 text-rose-300 ring-rose-400/30" },
  no_action: { label: "False alarm prevented", cls: "bg-violet-500/15 text-violet-300 ring-violet-400/30" },
  error: { label: "Error", cls: "bg-rose-500/15 text-rose-300 ring-rose-400/30" },
};

export default function AgentConsole({ snap }: { snap: Snapshot }) {
  const incidents = snap.incidents;
  const [selected, setSelected] = useState<string | null>(null);
  const newest = incidents[0]?.id;
  const lastNewest = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (newest && newest !== lastNewest.current) setSelected(newest);
    lastNewest.current = newest;
    if (!newest) setSelected(null);
  }, [newest]);
  const inc = incidents.find((i) => i.id === selected) ?? incidents[0];

  return (
    <section className="flex min-h-0 flex-1 flex-col rounded-2xl border border-white/10 bg-ink-900/80">
      <header className="flex items-center gap-3 border-b border-white/10 px-4 py-3">
        <Cpu size={18} className="text-sky-400" />
        <h2 className="text-[15px] font-semibold">AI Agent Console</h2>
        {/* <EngineBadge llm={snap.demo.llm} /> */}
        <span className="ml-auto flex items-center gap-1.5 text-[11px] text-emerald-300"><span className="size-2 animate-pulse rounded-full bg-emerald-400" />Monitoring live</span>
      </header>

      {incidents.length > 0 && (
        <div className="scroll-thin flex gap-2 overflow-x-auto border-b border-white/5 px-4 py-2.5">
          {incidents.slice(0, 10).map((i) => (
            <button key={i.id} onClick={() => setSelected(i.id)}
              className={`flex shrink-0 items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-[11.5px] ring-1 transition ${i.id === inc?.id ? "bg-white/10 ring-white/25" : "bg-white/[0.03] ring-white/10 hover:bg-white/[0.06]"}`}>
              <span className={`size-1.5 rounded-full ${i.status === "running" ? "animate-pulse bg-sky-400" : i.status === "escalated" ? "bg-rose-400" : i.status === "refund_pending" ? "bg-amber-400" : i.status === "no_action" ? "bg-violet-400" : "bg-emerald-400"}`} />
              <span className="font-medium text-slate-200">{i.title}</span>
              <span className="text-slate-500">{time(i.created_at)}</span>
            </button>
          ))}
        </div>
      )}

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {!inc ? <EmptyState /> : <IncidentView inc={inc} />}
      </div>

      <ActivityFeed items={snap.activity} />
    </section>
  );
}

export function EngineBadge({ llm, showHealth = false }: { llm: LlmStatus; showHealth?: boolean }) {
  if (llm.mode === "groq") {
    const degraded = showHealth && !!llm.last_error;
    return (
      <span title={llm.last_error ?? "Connected"} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ring-1 ${degraded ? "bg-amber-500/15 text-amber-300 ring-amber-400/30" : "bg-fuchsia-500/15 text-fuchsia-300 ring-fuchsia-400/30"}`}>
        Groq · {llm.model?.replace("openai/", "")}{degraded ? " · last call fell back" : ""}
      </span>
    );
  }
  return <span title={llm.reason ?? ""} className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-semibold text-amber-300 ring-1 ring-amber-400/30">Rule fallback mode</span>;
}

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 py-10 text-center">
      <div className="grid size-14 place-items-center rounded-2xl bg-sky-500/10 text-sky-400 ring-1 ring-sky-400/20"><Radar size={26} /></div>
      <div className="text-[15px] font-semibold">Watching every transfer and app session</div>
      <p className="max-w-sm text-[12.5px] text-slate-400">Make a transfer on the phone. When something goes wrong, the agents detect it, work out what happened, fix it and tell the customer before they notice.</p>
      <div className="mt-2 flex flex-wrap justify-center gap-1.5">
        {ORDER.map((s) => <span key={s} className="flex items-center gap-1 rounded-full bg-white/5 px-2.5 py-1 text-[11px] text-slate-400 ring-1 ring-white/10">{STEP_META[s].icon}{STEP_META[s].label}</span>)}
      </div>
    </div>
  );
}

function IncidentView({ inc }: { inc: Incident }) {
  const o = OUTCOME[inc.status] ?? OUTCOME.running;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-slate-500">{inc.id}</span>
        <h3 className="text-[15px] font-semibold">{inc.title}</h3>
        <span className={`ml-auto rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ${o.cls}`}>{o.label}</span>
      </div>
      <Pipeline inc={inc} />
      <div className="space-y-3">
        <AnimatePresence initial={false}>
          {ORDER.filter((s) => inc.steps[s].status !== "pending").map((s) => (
            <motion.div key={s} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
              <StepCard name={s} step={inc.steps[s]} inc={inc} />
            </motion.div>
          ))}
        </AnimatePresence>
        {inc.follow_ups.map((f, i) => (
          <div key={i} className="rounded-xl border border-emerald-400/30 bg-emerald-500/5 px-3.5 py-2.5 text-[12.5px] text-emerald-200">
            <span className="mr-2 font-mono text-[11px] text-emerald-400/70">{time(f.ts)}</span>{f.summary}
          </div>
        ))}
        {inc.outcome && inc.status !== "running" && (
          <div className="rounded-xl bg-white/[0.04] px-3.5 py-2.5 text-[12.5px] text-slate-300 ring-1 ring-white/10">
            <span className="font-semibold text-slate-100">Outcome: </span>{inc.outcome}
          </div>
        )}
      </div>
    </div>
  );
}

function Pipeline({ inc }: { inc: Incident }) {
  return (
    <div className="flex items-stretch">
      {ORDER.map((s, idx) => {
        const st = inc.steps[s];
        return (
          <div key={s} className="flex min-w-0 flex-1 items-center">
            <div className={`flex min-w-0 flex-1 flex-col items-center gap-1 rounded-xl border px-1.5 py-2.5 text-center transition-colors duration-300 ${STATUS_STYLE[st.status]}`}>
              <div className="flex items-center gap-1">{st.status === "done" ? <Check size={15} /> : st.status === "failed" ? <X size={15} /> : st.status === "skipped" ? <CircleSlash size={14} /> : STEP_META[s].icon}</div>
              <div className="truncate text-[11.5px] font-semibold">{STEP_META[s].label}</div>
              <div className="truncate text-[10px] opacity-70">{st.ms != null && st.status !== "skipped" ? `${st.ms < 1000 ? st.ms + " ms" : (st.ms / 1000).toFixed(1) + " s"}` : STEP_META[s].sub}</div>
            </div>
            {idx < ORDER.length - 1 && (
              <div className={`h-0.5 w-3 shrink-0 ${inc.steps[ORDER[idx + 1]].status !== "pending" ? "bg-sky-400/60" : "bg-white/10"}`} />
            )}
          </div>
        );
      })}
    </div>
  );
}

function StepCard({ name, step, inc }: { name: StepName; step: Step; inc: Incident }) {
  const meta = STEP_META[name];
  const d = step.details ?? {};
  return (
    <div className={`rounded-xl border px-3.5 py-3 ${step.status === "skipped" ? "border-white/5 bg-white/[0.015]" : "border-white/10 bg-white/[0.03]"}`}>
      <div className="flex items-center gap-2 text-[12px]">
        <span className={step.status === "skipped" ? "text-slate-600" : "text-sky-300"}>{meta.icon}</span>
        <span className="font-semibold text-slate-200">{name === "escalation" ? "Ticket / Escalation" : meta.label} Agent</span>
        {step.status === "running" && <span className="text-sky-300">working…</span>}
        {step.ms != null && step.status !== "running" && step.status !== "skipped" && <span className="ml-auto font-mono text-[10.5px] text-slate-500">{step.ms} ms</span>}
      </div>
      {step.summary && <p className={`mt-1.5 text-[12.5px] leading-relaxed ${step.status === "skipped" ? "text-slate-500" : "text-slate-300"}`}>{step.summary}</p>}

      {name === "detection" && d.facts && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {Object.entries(d.facts as Record<string, unknown>).filter(([k]) => !k.endsWith("ids")).map(([k, v]) => (
            <span key={k} className="rounded-md bg-white/5 px-2 py-0.5 font-mono text-[10.5px] text-slate-400">{k}: {Array.isArray(v) ? v.join(", ") : String(v)}</span>
          ))}
        </div>
      )}
      {name === "reasoning" && step.status === "done" && inc.verdict && <ReasoningDetail inc={inc} />}
      {name === "action" && Array.isArray(d.checks) && d.checks.length > 0 && (
        <ul className="mt-2 grid gap-1 sm:grid-cols-2">
          {d.checks.map((c: { check: string; passed: boolean }) => (
            <li key={c.check} className={`flex items-center gap-1.5 text-[11.5px] ${c.passed ? "text-emerald-300" : "text-rose-300"}`}>
              {c.passed ? <ShieldCheck size={13} /> : <AlertOctagon size={13} />}{c.check}
            </li>
          ))}
        </ul>
      )}
      {name === "escalation" && d.ticket && (
        <div className={`mt-2 rounded-lg p-2.5 text-[12px] ring-1 ${d.ticket.refund_request ? "bg-amber-500/5 ring-amber-400/20" : "bg-rose-500/5 ring-rose-400/20"}`}>
          <div className={`font-semibold ${d.ticket.refund_request ? "text-amber-200" : "text-rose-200"}`}>{d.ticket.id} · {d.ticket.title}</div>
          {d.ticket.transaction && (
            <div className="mt-1 font-mono text-[10.5px] text-slate-400">
              {d.ticket.transaction.transfer_id} · RRN {d.ticket.transaction.rrn} · debited {d.ticket.transaction.debits.length}× · refunded ₹{d.ticket.transaction.total_refunded.toLocaleString("en-IN")} · still owed ₹{d.ticket.transaction.excess_debit_outstanding.toLocaleString("en-IN")}
            </div>
          )}
          <div className="mt-1 text-slate-300">{d.ticket.summary}</div>
        </div>
      )}
      {name === "notification" && d.notification && (
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <MessageBubble title={d.notification.title_en} body={d.notification.body_en} tag="EN" engine={d.notification.engine} />
          <MessageBubble title={d.notification.title_hi} body={d.notification.body_hi} tag="हिं" engine={d.notification.engine} />
          {d.guard_note && <div className="text-[11px] text-amber-300 sm:col-span-2">⚠ {d.guard_note}</div>}
          {d.count > 1 && <div className="text-[11px] text-slate-400 sm:col-span-2">+ {d.count - 1} more customers notified</div>}
        </div>
      )}
    </div>
  );
}

function ReasoningDetail({ inc }: { inc: Incident }) {
  const v = inc.verdict!;
  const [open, setOpen] = useState(false);
  const conf = Math.round(v.confidence * 100);
  return (
    <div className="mt-2 space-y-2.5">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        {v.engine === "groq" ? (
          <span className="rounded-full bg-fuchsia-500/15 px-2 py-0.5 font-semibold text-fuchsia-300 ring-1 ring-fuchsia-400/30">
            Groq · {v.model?.replace("openai/", "")} · {v.mode === "evidence" ? "evidence mode" : "agentic tool-calling"}{v.llm_round_trips ? ` · ${v.llm_round_trips} round-trip${v.llm_round_trips > 1 ? "s" : ""}` : ""}{v.tokens ? ` · ${v.tokens.toLocaleString()} tokens` : ""}
          </span>
        ) : (
          <span title={v.fallback_reason ?? ""} className="rounded-full bg-amber-500/15 px-2 py-0.5 font-semibold text-amber-300 ring-1 ring-amber-400/30">
            Rule engine{v.fallback_reason ? " · AI unavailable, safe fallback" : ""}
          </span>
        )}
        <span className="rounded-full bg-white/5 px-2 py-0.5 text-slate-300 ring-1 ring-white/10">Verdict: <b>{titleCase(v.verdict)}</b></span>
        <span className="rounded-full bg-white/5 px-2 py-0.5 text-slate-300 ring-1 ring-white/10">Action: <b>{titleCase(v.recommended_action)}</b></span>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-20 text-[11px] text-slate-400">Confidence</span>
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/10">
          <motion.div initial={{ width: 0 }} animate={{ width: `${conf}%` }} transition={{ duration: 0.6 }}
            className={`h-full rounded-full ${conf >= 75 ? "bg-emerald-400" : "bg-amber-400"}`} />
        </div>
        <span className="w-9 text-right font-mono text-[11px] text-slate-300">{conf}%</span>
      </div>
      <blockquote className="border-l-2 border-fuchsia-400/50 pl-3 text-[12.5px] italic leading-relaxed text-slate-200">{v.reasoning}</blockquote>
      {v.evidence?.length > 0 && (
        <ul className="space-y-0.5">
          {v.evidence.map((e, i) => <li key={i} className="flex gap-1.5 text-[11.5px] text-slate-400"><span className="text-sky-400">•</span>{e}</li>)}
        </ul>
      )}
      {v.tool_calls?.length > 0 && (
        <div>
          <button onClick={() => setOpen(!open)} className="flex items-center gap-1 text-[11.5px] font-medium text-sky-300 hover:text-sky-200">
            <ChevronDown size={13} className={`transition ${open ? "rotate-180" : ""}`} />
            {v.tool_calls.length} tool call{v.tool_calls.length > 1 ? "s" : ""}: {v.tool_calls.map((t) => t.tool).join(", ")}
          </button>
          {open && (
            <div className="mt-1.5 space-y-1.5">
              {v.tool_calls.map((t, i) => (
                <div key={i} className="rounded-lg bg-black/30 p-2 font-mono text-[10.5px] leading-relaxed ring-1 ring-white/5">
                  <div className="text-sky-300">{t.tool}({Object.entries(t.args).map(([k, val]) => `${k}=${JSON.stringify(val)}`).join(", ")})</div>
                  <div className="mt-0.5 break-all text-slate-400">→ {t.result}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function MessageBubble({ title, body, tag, engine }: { title: string; body: string; tag: string; engine: string }) {
  return (
    <div className="rounded-xl bg-white p-2.5 text-slate-800">
      <div className="flex items-center gap-1.5 text-[10px] font-semibold text-slate-500">
        <span className="rounded bg-indigo-100 px-1 text-indigo-700">{tag}</span>Push + SMS
        <span className="ml-auto font-normal">{engine === "groq" ? "AI-written" : "Approved template"}</span>
      </div>
      <div className="mt-1 text-[12px] font-semibold">{title}</div>
      <div className="text-[11.5px] leading-snug text-slate-600">{body}</div>
    </div>
  );
}

function ActivityFeed({ items }: { items: Snapshot["activity"] }) {
  return (
    <div className="border-t border-white/10 px-4 py-2.5">
      <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500"><Activity size={12} />Event stream</div>
      <div className="scroll-thin max-h-[86px] space-y-0.5 overflow-y-auto">
        {items.length === 0 && <div className="text-[11.5px] text-slate-600">Waiting for events…</div>}
        {items.map((a, i) => (
          <div key={i} className="flex gap-2 font-mono text-[10.5px]">
            <span className="text-slate-600">{ago(a.ts)}</span>
            <span className="text-slate-400">{a.event}</span>
            <span className="text-slate-500">{a.summary}</span>
            <span className={`ml-auto shrink-0 ${a.flagged ? "text-amber-300" : "text-emerald-400/80"}`}>{a.result}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
