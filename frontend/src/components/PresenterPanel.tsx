import { AnimatePresence, motion } from "framer-motion";
import { CalendarClock, CheckCircle2, Languages, Loader2, PlugZap, RotateCcw, X, Zap } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import type { Snapshot } from "../types";
import { EngineBadge } from "./AgentConsole";

type Scenario = { id: string; title: string; fault: string; doThis: string; say: string };

const SCENARIOS: Scenario[] = [
  { id: "1", title: "Normal transfer", fault: "normal", doThis: "Send ₹5,000 to Rahul.", say: "Everything works, and the AI stays quiet. No spam." },
  { id: "2", title: "Double debit", fault: "double_debit", doThis: "Send ₹5,000 to Rahul, then click “Initiate refund” on the ticket.", say: "A switch retry debited her twice. Within seconds the AI verifies it in the ledger, raises a P1 ticket with the full transaction record, and tells Priya the extra ₹5,000 will be refunded in 3–5 working days. The AI never moves money: a bank employee initiates the refund in one click, with nothing to ask the customer." },
  { id: "3", title: "Debited, not credited", fault: "debit_no_credit", doThis: "Send ₹5,000 to Rahul, then click “Initiate refund” on the ticket.", say: "Rahul’s bank timed out. Money left Priya but never arrived. The AI raises a refund ticket and tells her before she notices; bank staff refund it well within RBI timelines." },
  { id: "4a", title: "App crash ×2: never sent", fault: "crash_not_submitted", doThis: "Send ₹5,000 → app crashes → Reopen → Pay again → crashes → Reopen.", say: "The AI checked first: no money moved, so a one-tap retry is safe." },
  { id: "4b", title: "App crash ×2: it went through", fault: "crash_after_success", doThis: "Send ₹5,000 → app crashes → Reopen (crashes again) → Reopen.", say: "This time the money DID go. A retry would double-pay, so the AI confirms success instead." },
  { id: "5", title: "Limit exceeded", fault: "normal", doThis: "Send ₹2,00,000 to Rahul.", say: "Declined by the daily limit. The AI turns frustration into a one-tap fix." },
  { id: "6", title: "Looks like a duplicate, isn’t", fault: "normal", doThis: "Send ₹500 “Lunch”, then ₹500 “Movie” to Rahul.", say: "Rules alone would raise a false alarm. The AI reads her history and stays silent." },
  { id: "7", title: "Stuck pending", fault: "pending", doThis: "Send ₹5,000 to Rahul and wait ~12 s.", say: "The AI tells her not to retry, then confirms automatically when the network completes it." },
];

export default function PresenterPanel({ snap, open, onClose }: { snap: Snapshot; open: boolean; onClose: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [armed, setArmed] = useState<string | null>(null);
  const [check, setCheck] = useState<string | null>(null);
  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    try { await fn(); } finally { setBusy(null); }
  };
  const fault = snap.demo.fault_mode;

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} className="fixed inset-0 z-40 bg-black/40" />
          <motion.aside initial={{ x: 440 }} animate={{ x: 0 }} exit={{ x: 440 }} transition={{ type: "spring", stiffness: 320, damping: 32 }}
            className="scroll-thin fixed inset-y-0 right-0 z-50 w-full max-w-[420px] overflow-y-auto border-l border-white/10 bg-ink-850 p-5 shadow-2xl">
            <div className="flex items-center gap-2">
              <Zap size={18} className="text-amber-300" />
              <h2 className="text-[16px] font-semibold">Presenter controls</h2>
              <button aria-label="Close" onClick={onClose} className="ml-auto rounded-lg p-1.5 hover:bg-white/10"><X size={18} /></button>
            </div>
            <p className="mt-1 text-[12px] text-slate-400">Hidden from the audience. Arm a scenario, then act on the phone. Shortcut: Ctrl + Shift + P.</p>

            <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl bg-white/[0.04] p-3 ring-1 ring-white/10">
              <span className="text-[12px] text-slate-400">Next transfer:</span>
              <span className={`rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${fault === "normal" ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300"}`}>
                {snap.demo.fault_modes[fault] ?? fault}
              </span>
            </div>

            <div className="mt-4 space-y-2">
              {SCENARIOS.map((s) => (
                <div key={s.id} className={`rounded-xl border p-3 ${armed === s.id ? "border-sky-400/60 bg-sky-500/10" : "border-white/10 bg-white/[0.02]"}`}>
                  <div className="flex items-center gap-2">
                    <span className="grid size-6 place-items-center rounded-md bg-white/10 text-[11px] font-bold">{s.id}</span>
                    <span className="text-[13px] font-semibold">{s.title}</span>
                    <button onClick={() => run(s.id, async () => { await api.setFault(s.fault); setArmed(s.id); })}
                      className="ml-auto flex items-center gap-1 rounded-lg bg-sky-500 px-2.5 py-1 text-[11.5px] font-semibold text-slate-950 hover:bg-sky-400">
                      {busy === s.id ? <Loader2 size={12} className="animate-spin" /> : armed === s.id ? <CheckCircle2 size={12} /> : null}Arm
                    </button>
                  </div>
                  {armed === s.id && (
                    <div className="mt-2 space-y-1 text-[12px]">
                      <div><span className="font-semibold text-sky-300">Do: </span><span className="text-slate-200">{s.doThis}</span></div>
                      <div><span className="font-semibold text-amber-300">Say: </span><span className="italic text-slate-300">{s.say}</span></div>
                    </div>
                  )}
                </div>
              ))}
              <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3">
                <div className="flex items-center gap-2">
                  <span className="grid size-6 place-items-center rounded-md bg-white/10 text-[11px] font-bold">9</span>
                  <span className="text-[13px] font-semibold">Quarter-end outreach</span>
                  <button onClick={() => run("q", () => api.quarterEnd())}
                    className="ml-auto flex items-center gap-1 rounded-lg bg-violet-500 px-2.5 py-1 text-[11.5px] font-semibold text-white hover:bg-violet-400">
                    {busy === "q" ? <Loader2 size={12} className="animate-spin" /> : <CalendarClock size={12} />}Fast-forward
                  </button>
                </div>
                <div className="mt-1.5 text-[12px] italic text-slate-400">“No problem at all. The AI anticipates a need: certificates arrive before tax season.”</div>
              </div>
            </div>

            <div className="mt-5 grid grid-cols-2 gap-2">
              <button onClick={() => run("lang", () => api.setLanguage(snap.demo.language === "en" ? "hi" : "en"))}
                className="flex items-center justify-center gap-1.5 rounded-xl bg-white/5 py-2.5 text-[12.5px] font-semibold ring-1 ring-white/10 hover:bg-white/10">
                <Languages size={15} />Phone language: {snap.demo.language === "en" ? "English" : "हिंदी"}
              </button>
              <button onClick={() => run("reset", async () => { await api.reset(); setArmed(null); })}
                className="flex items-center justify-center gap-1.5 rounded-xl bg-rose-500/15 py-2.5 text-[12.5px] font-semibold text-rose-200 ring-1 ring-rose-400/30 hover:bg-rose-500/25">
                {busy === "reset" ? <Loader2 size={15} className="animate-spin" /> : <RotateCcw size={15} />}Reset demo
              </button>
            </div>

            <div className="mt-5 rounded-xl bg-white/[0.04] p-3 ring-1 ring-white/10">
              <div className="flex items-center gap-2 text-[12.5px] font-semibold">AI engine <EngineBadge llm={snap.demo.llm} showHealth /></div>
              {snap.demo.llm.mode === "fallback" && <div className="mt-1 text-[11.5px] text-amber-300">{snap.demo.llm.reason}</div>}
              {snap.demo.llm.last_error && <div className="mt-1 break-words text-[11px] text-amber-300">Last error: {snap.demo.llm.last_error}</div>}
              <button onClick={() => run("llm", async () => setCheck(JSON.stringify(await api.llmCheck())))}
                className="mt-2 flex items-center gap-1.5 rounded-lg bg-white/5 px-3 py-1.5 text-[12px] ring-1 ring-white/10 hover:bg-white/10">
                {busy === "llm" ? <Loader2 size={13} className="animate-spin" /> : <PlugZap size={13} />}Test Groq connection
              </button>
              {check && <div className="mt-1.5 break-words font-mono text-[10.5px] text-slate-400">{check}</div>}
              <p className="mt-2 text-[11px] text-slate-500">
                Groq’s free tier allows ~8,000 tokens/min for gpt-oss-120b (≈ 2–3 scenarios per minute). Leave ~30 s between scenarios.
                If the limit is hit, the agents switch to safe rule-based reasoning automatically.
              </p>
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
