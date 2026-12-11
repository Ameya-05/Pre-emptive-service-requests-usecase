import { Building2, Landmark, LayoutDashboard, MonitorSmartphone, SlidersHorizontal, Split } from "lucide-react";
import { useEffect, useState } from "react";
import AgentConsole, { EngineBadge } from "./components/AgentConsole";
import BankOps from "./components/BankOps";
import BeforeAfter from "./components/BeforeAfter";
import Dashboard from "./components/Dashboard";
import PhoneApp from "./components/PhoneApp";
import PresenterPanel from "./components/PresenterPanel";
import { LedgerPanel, ReceiverPanel, TicketBoard } from "./components/SidePanels";
import type { StaffRole } from "./types";
import { useLive } from "./useLive";

type Tab = "live" | "ops" | "impact" | "compare";

export default function App() {
  const { snap, connected, incoming, clearIncoming, resetTick } = useLive();
  const [tab, setTab] = useState<Tab>("live");
  const [presenter, setPresenter] = useState(false);
  const [role, setRole] = useState<StaffRole>("staff"); // shared by the live ticket board and the Bank operations tab

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "p") { e.preventDefault(); setPresenter((p) => !p); }
      if (e.key === "Escape") setPresenter(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (!snap) {
    return (
      <div className="grid h-full place-items-center p-6 text-center">
        <div>
          <div className="mx-auto grid size-12 animate-pulse place-items-center rounded-xl bg-indigo-600"><Landmark /></div>
          <p className="mt-3 text-[14px] text-slate-300">Connecting to the NovaBank AI backend…</p>
          <p className="mt-1 text-[12px] text-slate-500">If this persists, start the backend (start.bat) on port 8000.</p>
        </div>
      </div>
    );
  }

  const tabs: { id: Tab; label: string; icon: React.ReactNode }[] = [
    { id: "live", label: "Live demo", icon: <MonitorSmartphone size={15} /> },
    { id: "ops", label: "Bank operations", icon: <Building2 size={15} /> },
    // { id: "impact", label: "Impact dashboard", icon: <LayoutDashboard size={15} /> },
    // { id: "compare", label: "Before vs after", icon: <Split size={15} /> },
  ];

  return (
    <div className="flex min-h-full flex-col">
      <header className="sticky top-0 z-30 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-white/10 bg-ink-950/90 px-4 py-2.5 backdrop-blur sm:px-6">
        <div className="flex items-center gap-2.5">
          <div className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600"><Landmark size={17} /></div>
          <div className="leading-tight">
            <div className="text-[14px] font-bold">NovaBank <span className="font-normal text-slate-400">· Proactive Service AI</span></div>
            <div className="text-[10.5px] text-slate-500">Pre-emptive service requests · multi-agent demo</div>
          </div>
        </div>
        <nav className="flex gap-1 rounded-xl bg-white/[0.04] p-1 ring-1 ring-white/10">
          {tabs.map((t) => (
            <button key={t.id} onClick={() => setTab(t.id)}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium transition ${tab === t.id ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200"}`}>
              {t.icon}{t.label}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3">
          {/* <EngineBadge llm={snap.demo.llm} /> */}
          <span className={`flex items-center gap-1.5 text-[11px] ${connected ? "text-emerald-300" : "text-rose-300"}`}>
            <span className={`size-2 rounded-full ${connected ? "bg-emerald-400" : "bg-rose-400"}`} />{connected ? "Live" : "Reconnecting"}
          </span>
          <button onClick={() => setPresenter(true)} aria-label="Presenter controls"
            className="flex items-center gap-1.5 rounded-lg bg-white/5 px-2.5 py-1.5 text-[12px] ring-1 ring-white/10 hover:bg-white/10">
            <SlidersHorizontal size={14} /><span className="hidden sm:inline">Presenter</span>
          </button>
        </div>
      </header>

      {snap.backend_outdated && (
        <div role="alert" className="border-b border-amber-400/30 bg-amber-500/15 px-6 py-2 text-[12.5px] text-amber-200">
          The backend is running old code, so payment and refund timelines and refund actions won't work. Close the
          “NovaBank backend (port 8000)” window and run <b>start.bat</b> again.
        </div>
      )}

      {tab === "live" && (
        <main className="grid flex-1 gap-4 p-4 sm:p-5 lg:grid-cols-[372px_minmax(0,1fr)] 2xl:grid-cols-[372px_minmax(0,1fr)_380px]">
          <div className="flex justify-center lg:block"><PhoneApp snap={snap} incoming={incoming} clearIncoming={clearIncoming} resetTick={resetTick} /></div>
          <div className="flex min-h-[620px] flex-col lg:h-[760px]"><AgentConsole snap={snap} /></div>
          <div className="grid gap-4 lg:col-span-2 lg:grid-cols-3 2xl:col-span-1 2xl:flex 2xl:h-[760px] 2xl:flex-col">
            <ReceiverPanel snap={snap} />
            <LedgerPanel snap={snap} />
            <TicketBoard snap={snap} role={role} setRole={setRole} />
          </div>
        </main>
      )}
      {tab === "ops" && <BankOps snap={snap} role={role} setRole={setRole} />}
      {tab === "impact" && <Dashboard snap={snap} />}
      {tab === "compare" && <BeforeAfter />}

      <PresenterPanel snap={snap} open={presenter} onClose={() => setPresenter(false)} />
    </div>
  );
}
