import { BadgeIndianRupee, BellRing, CheckCircle2, Clock, FileCheck2, Headset, ShieldCheck, Sparkles, TicketX } from "lucide-react";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { inr, time, titleCase } from "../format";
import type { Snapshot } from "../types";

// Dark chart chrome + single-series hue from the validated reference palette (dark steps).
const C = { series: "#3987e5", grid: "#2c2c2a", axis: "#383835", muted: "#898781", ink: "#f0efec", ink2: "#c3c2b7" };

export default function Dashboard({ snap }: { snap: Snapshot }) {
  const m = snap.metrics;
  const tiles = [
    { label: "Issues detected proactively", value: m.issues_detected.toString(), icon: <Sparkles size={16} />, note: "before any customer complaint" },
    { label: "Auto-resolved", value: m.auto_resolved.toString(), icon: <CheckCircle2 size={16} />, note: "no money involved, no human needed" },
    { label: "Tickets raised for bank staff", value: m.tickets_raised.toString(), icon: <Headset size={16} />, note: `${m.tickets_open} open · full txn record attached` },
    { label: "False alarms prevented", value: m.false_alarms_prevented.toString(), icon: <ShieldCheck size={16} />, note: "AI judged activity legitimate" },
    { label: "Avg. time to notify customer", value: m.avg_seconds_to_notify != null ? `${m.avg_seconds_to_notify}s` : "–", icon: <Clock size={16} />, note: "vs ~3 days via complaint" },
    { label: "Money refunded to customers", value: inr(m.money_restored), icon: <BadgeIndianRupee size={16} />, note: "initiated by bank staff from AI tickets" },
    { label: "Complaints avoided", value: m.complaints_avoided.toString(), icon: <TicketX size={16} />, note: "calls the contact centre never got" },
    { label: "Interest certificates sent", value: m.certificates_sent.toString(), icon: <FileCheck2 size={16} />, note: "anticipated, not requested" },
  ];

  return (
    <div className="mx-auto max-w-7xl space-y-5 px-4 py-5 sm:px-6">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Executive impact</h1>
          <p className="text-[13px] text-slate-400">Live from this demo session. Every number below was produced by the agents you just watched.</p>
        </div>
        <div className="ml-auto rounded-2xl border border-emerald-400/30 bg-emerald-500/10 px-5 py-3 text-right">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-emerald-300">Estimated savings this session</div>
          <div className="text-3xl font-bold text-emerald-200">{inr(m.estimated_savings)}</div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {tiles.map((t) => (
          <div key={t.label} className="rounded-2xl border border-white/10 bg-ink-900/80 p-4">
            <div className="flex items-center gap-2 text-[12px] text-slate-400"><span className="text-sky-400">{t.icon}</span>{t.label}</div>
            <div className="mt-2 text-3xl font-bold">{t.value}</div>
            <div className="mt-0.5 text-[11.5px] text-slate-500">{t.note}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <section className="rounded-2xl border border-white/10 bg-ink-900/80 p-4 lg:col-span-3">
          <h2 className="text-[14px] font-semibold">Issues caught, by type</h2>
          <p className="text-[12px] text-slate-500">Each bar is a problem the customer would otherwise have reported.</p>
          <div className="mt-3 h-64">
            {m.by_type.length === 0 ? (
              <div className="grid h-full place-items-center text-[12.5px] text-slate-500">Run a scenario on the Live Demo tab to populate this chart.</div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={m.by_type} layout="vertical" margin={{ left: 8, right: 36, top: 4, bottom: 4 }} barCategoryGap={10}>
                  <CartesianGrid horizontal={false} stroke={C.grid} />
                  <XAxis type="number" allowDecimals={false} stroke={C.axis} tick={{ fill: C.muted, fontSize: 11 }} tickLine={false} />
                  <YAxis type="category" dataKey="type" width={150} stroke={C.axis} tick={{ fill: C.ink2, fontSize: 12 }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }}
                    contentStyle={{ background: "#1a1a19", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 10, color: C.ink, fontSize: 12 }}
                    itemStyle={{ color: C.ink }} labelStyle={{ color: C.ink2 }} formatter={(v: number) => [v, "Issues"]} />
                  <Bar dataKey="count" fill={C.series} radius={[0, 4, 4, 0]} maxBarSize={22}>
                    <LabelList dataKey="count" position="right" fill={C.ink2} fontSize={12} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>
        <RoiCalculator snap={snap} />
      </div>

      <section className="rounded-2xl border border-white/10 bg-ink-900/80 p-4">
        <h2 className="text-[14px] font-semibold">AI decision log (audit trail)</h2>
        <div className="scroll-thin mt-3 overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-[12.5px]">
            <thead className="text-[11px] uppercase tracking-wide text-slate-500">
              <tr><th className="py-2 pr-3 font-semibold">Time</th><th className="pr-3 font-semibold">Issue</th><th className="pr-3 font-semibold">AI verdict</th>
                <th className="pr-3 font-semibold">Confidence</th><th className="pr-3 font-semibold">Engine</th><th className="pr-3 font-semibold">Outcome</th></tr>
            </thead>
            <tbody className="tabular">
              {snap.incidents.length === 0 && <tr><td colSpan={6} className="py-4 text-slate-500">No decisions yet.</td></tr>}
              {snap.incidents.map((i) => (
                <tr key={i.id} className="border-t border-white/5 align-top">
                  <td className="py-2 pr-3 text-slate-400">{time(i.created_at)}</td>
                  <td className="pr-3">{i.title}</td>
                  <td className="pr-3">{i.verdict ? titleCase(i.verdict.verdict) : "…"}</td>
                  <td className="pr-3">{i.verdict ? `${Math.round(i.verdict.confidence * 100)}%` : "…"}</td>
                  <td className="pr-3 text-slate-400">{i.verdict?.engine === "groq" ? "gpt-oss-120b" : i.verdict ? "Rules" : "…"}</td>
                  <td className="py-2 pr-3 text-slate-300">{i.outcome ?? "Running…"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <p className="text-[11.5px] text-slate-500">
        Illustrative assumptions (configurable in backend/.env): {inr(m.assumptions.cost_per_complaint)} per complaint handled by the contact centre;
        RBI failed-transaction compensation of {inr(m.assumptions.penalty_per_day)}/day avoided for a typical {m.assumptions.penalty_days_avoided}-day manual
        resolution. Validate against the prospect bank’s own figures before quoting.
      </p>
    </div>
  );
}

function RoiCalculator({ snap }: { snap: Snapshot }) {
  const [txns, setTxns] = useState(50); // lakh digital transfers / month
  const [rate, setRate] = useState(0.2); // % with an issue
  const [auto, setAuto] = useState(70); // % auto-resolvable
  const cost = snap.metrics.assumptions.cost_per_complaint;
  const r = useMemo(() => {
    const issues = txns * 100000 * (rate / 100) * 12;
    const avoided = issues * (auto / 100);
    return { issues, avoided, savings: avoided * cost };
  }, [txns, rate, auto, cost]);
  const fmtCr = (v: number) => (v >= 1e7 ? `₹${(v / 1e7).toFixed(1)} Cr` : inr(v));
  return (
    <section className="rounded-2xl border border-white/10 bg-ink-900/80 p-4 lg:col-span-2">
      <h2 className="text-[14px] font-semibold">At your bank’s scale</h2>
      <p className="text-[12px] text-slate-500">Projection. Adjust to the prospect’s volumes.</p>
      <div className="mt-4 space-y-4">
        <Slider label="Digital transfers / month" value={`${txns} lakh`} min={5} max={500} step={5} v={txns} set={setTxns} />
        <Slider label="Transfers hitting an issue" value={`${rate.toFixed(2)}%`} min={0.05} max={1} step={0.05} v={rate} set={setRate} />
        <Slider label="Resolved by agents without a human" value={`${auto}%`} min={30} max={95} step={5} v={auto} set={setAuto} />
      </div>
      <div className="mt-5 grid grid-cols-2 gap-3">
        <div className="rounded-xl bg-white/[0.04] p-3 ring-1 ring-white/10">
          <div className="text-[11px] text-slate-400">Complaints avoided / year</div>
          <div className="text-xl font-bold">{Math.round(r.avoided).toLocaleString("en-IN")}</div>
        </div>
        <div className="rounded-xl bg-emerald-500/10 p-3 ring-1 ring-emerald-400/30">
          <div className="text-[11px] text-emerald-300">Contact-centre savings / year</div>
          <div className="text-xl font-bold text-emerald-200">{fmtCr(r.savings)}</div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-500"><BellRing size={12} />Excludes penalty avoidance, retention and NPS uplift.</div>
    </section>
  );
}

function Slider({ label, value, min, max, step, v, set }: { label: string; value: string; min: number; max: number; step: number; v: number; set: (n: number) => void }) {
  return (
    <label className="block">
      <div className="flex justify-between text-[12px]"><span className="text-slate-300">{label}</span><span className="font-semibold tabular">{value}</span></div>
      <input type="range" min={min} max={max} step={step} value={v} onChange={(e) => set(Number(e.target.value))} className="mt-1.5 w-full accent-sky-400" />
    </label>
  );
}
