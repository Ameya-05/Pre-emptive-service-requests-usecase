import { motion } from "framer-motion";
import { Bot, Play, RotateCcw, UserRound } from "lucide-react";
import { useEffect, useState } from "react";

const OLD = [
  { t: "Day 0 · 14:02", text: "₹5,000 transfer debited twice (switch retry). Nobody notices." },
  { t: "Day 3 · 09:15", text: "Priya spots the duplicate in her statement and gets anxious." },
  { t: "Day 3 · 09:20", text: "Calls the contact centre. 12 minutes in the IVR queue." },
  { t: "Day 3 · 09:41", text: "Agent asks for date, amount, RRN, screenshots. Ticket raised." },
  { t: "Day 5", text: "Back-office checks the switch logs manually." },
  { t: "Day 7", text: "Reversal posted. RBI compensation now payable for the delay." },
];
const NEW = [
  { t: "+0.0 s", text: "Detection Agent sees two debits sharing one RRN on the live stream." },
  { t: "+1.5 s", text: "Reasoning Agent (gpt-oss-120b) checks ledger + beneficiary bank: technical duplicate, 97% confident." },
  { t: "+2.2 s", text: "Action Agent passes 3 verification checks. The AI never moves money." },
  { t: "+2.5 s", text: "Ticket Agent raises a P1 refund ticket with the full transaction record for bank staff." },
  { t: "+2.8 s", text: "Notification Agent: “The extra ₹5,000 will be refunded within 3-5 working days. Ref TKT-…” (English + Hindi)" },
  { t: "Later", text: "A bank employee clicks “Initiate refund”. Priya is told it’s credited. No call, nothing to explain." },
];

const COMPARE = [
  ["Customer informed", "Day 3, when she notices", "~3 seconds, before she notices"],
  ["Refund", "~7 days, after a complaint", "3–5 working days, no complaint needed"],
  ["Customer effort", "Notice, call, explain, wait", "None"],
  ["Contact-centre cost", "₹250+ per complaint", "≈ ₹0"],
  ["RBI delay compensation", "At risk", "Avoided"],
  ["Customer feeling", "Anxious, frustrated", "Looked after"],
];

export default function BeforeAfter() {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const total = Math.max(OLD.length, NEW.length);
  useEffect(() => {
    if (!playing) return;
    if (step >= total) { setPlaying(false); return; }
    const t = window.setTimeout(() => setStep((s) => s + 1), 1100);
    return () => window.clearTimeout(t);
  }, [playing, step, total]);

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Same problem, two banks</h1>
          <p className="text-[13px] text-slate-400">A duplicate debit of ₹5,000: today’s reactive journey vs the proactive AI journey.</p>
        </div>
        <div className="ml-auto flex gap-2">
          <button onClick={() => { setStep(0); setPlaying(true); }} className="flex items-center gap-1.5 rounded-xl bg-sky-500 px-4 py-2 text-[13px] font-semibold text-slate-950 hover:bg-sky-400"><Play size={15} />Play</button>
          <button onClick={() => { setPlaying(false); setStep(total); }} className="rounded-xl bg-white/5 px-3 py-2 text-[13px] ring-1 ring-white/10 hover:bg-white/10">Show all</button>
          <button aria-label="Restart" onClick={() => { setPlaying(false); setStep(0); }} className="rounded-xl bg-white/5 px-3 py-2 ring-1 ring-white/10 hover:bg-white/10"><RotateCcw size={15} /></button>
        </div>
      </div>

      <div className="mt-6 grid gap-5 md:grid-cols-2">
        <Column title="Today: reactive" icon={<UserRound size={17} />} tone="rose" items={OLD} shown={step} />
        <Column title="With Proactive Service AI" icon={<Bot size={17} />} tone="emerald" items={NEW} shown={step} />
      </div>

      <div className="mt-6 overflow-hidden rounded-2xl border border-white/10">
        <table className="w-full text-left text-[13px]">
          <thead className="bg-white/[0.04] text-[11px] uppercase tracking-wide text-slate-400">
            <tr><th className="px-4 py-2.5 font-semibold" /><th className="px-4 font-semibold text-rose-300">Today</th><th className="px-4 font-semibold text-emerald-300">With AI</th></tr>
          </thead>
          <tbody>
            {COMPARE.map(([k, a, b]) => (
              <tr key={k} className="border-t border-white/5">
                <td className="px-4 py-2.5 text-slate-400">{k}</td><td className="px-4 text-slate-200">{a}</td><td className="px-4 font-semibold text-emerald-200">{b}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Column({ title, icon, tone, items, shown }: { title: string; icon: React.ReactNode; tone: "rose" | "emerald"; items: { t: string; text: string }[]; shown: number }) {
  const c = tone === "rose"
    ? { ring: "border-rose-400/25", head: "text-rose-300", dot: "bg-rose-400", line: "bg-rose-400/30" }
    : { ring: "border-emerald-400/25", head: "text-emerald-300", dot: "bg-emerald-400", line: "bg-emerald-400/30" };
  return (
    <section className={`rounded-2xl border ${c.ring} bg-ink-900/80 p-5`}>
      <h2 className={`flex items-center gap-2 text-[15px] font-semibold ${c.head}`}>{icon}{title}</h2>
      <ol className="relative mt-4 space-y-4 pl-5">
        <span className={`absolute bottom-1 left-[5px] top-1 w-px ${c.line}`} />
        {items.map((it, i) => (
          <motion.li key={i} initial={false} animate={{ opacity: i < shown ? 1 : 0.15, x: i < shown ? 0 : 6 }} transition={{ duration: 0.35 }} className="relative">
            <span className={`absolute -left-5 top-1.5 size-2.5 rounded-full ${c.dot}`} />
            <div className="font-mono text-[11px] text-slate-500">{it.t}</div>
            <div className="text-[13.5px] text-slate-200">{it.text}</div>
          </motion.li>
        ))}
      </ol>
    </section>
  );
}
