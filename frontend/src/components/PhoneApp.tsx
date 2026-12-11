import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowDownLeft, ArrowLeft, ArrowUpRight, Bell, CheckCircle2, ChevronRight, Clock3, Eye, EyeOff, FileText, History,
  Landmark, Loader2, Lock, Receipt, Send, ShieldCheck, Signal, Sparkles, Wifi, XCircle, BatteryFull, Delete, AlertTriangle,
  RotateCcw,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, uid } from "../api";
import { dateShort, inr, time } from "../format";
import type { Certificate, Draft, Notification, NotificationAction, Snapshot, Transfer } from "../types";
import { REFUND_STATUS, refundSteps, Tracker, TRANSFER_STATUS } from "./Tracker";

type Screen =
  | "home" | "payees" | "amount" | "review" | "mpin" | "processing" | "result" | "history" | "inbox" | "limit"
  | "certificate" | "splash" | "track";
type CrashState = { mode: "not_submitted" | "after_success"; count: number } | null;

type Props = {
  snap: Snapshot;
  incoming: Notification | null;
  clearIncoming: () => void;
  resetTick: number;
};

export default function PhoneApp({ snap, incoming, clearIncoming, resetTick }: Props) {
  const [screen, setScreen] = useState<Screen>("home");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [sessionId, setSessionId] = useState(uid());
  const [result, setResult] = useState<Transfer | null>(null);
  const [crash, setCrash] = useState<CrashState>(null);
  const [crashCount, setCrashCount] = useState(0);
  const [banner, setBanner] = useState<Notification | null>(null);
  const [badge, setBadge] = useState<string | null>(null);
  const [limitOffer, setLimitOffer] = useState<{ new_limit: number; draft: Draft } | null>(null);
  const [mpinPurpose, setMpinPurpose] = useState<"transfer" | "limit">("transfer");
  const [cert, setCert] = useState<Certificate | null>(null);
  const [trackId, setTrackId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const bannerTimer = useRef<number | undefined>(undefined);
  const lang = snap.demo.language;

  // incoming push notification -> banner
  useEffect(() => {
    if (!incoming) return;
    setBanner(incoming);
    clearIncoming();
    window.clearTimeout(bannerTimer.current);
    bannerTimer.current = window.setTimeout(() => setBanner(null), 12000);
  }, [incoming, clearIncoming]);

  // presenter pressed "Reset demo"
  useEffect(() => {
    setScreen("home"); setDraft(null); setResult(null); setCrash(null); setCrashCount(0); setBanner(null);
    setBadge(null); setLimitOffer(null); setCert(null); setTrackId(null); setError(null); setSessionId(uid());
  }, [resetTick]);

  const payee = useMemo(() => snap.payees.find((p) => p.id === draft?.payee_id), [snap.payees, draft]);
  const unread = snap.notifications.filter((n) => !n.read).length;
  // live copies from the snapshot, so trackers move as the bank acts
  const liveResult = result ? snap.transfers.find((x) => x.id === result.id) ?? result : null;
  const tracked = snap.transfers.find((x) => x.id === trackId) ?? null;
  const openTrack = (id: string) => { setTrackId(id); setScreen("track"); };

  const startNewSession = () => { setSessionId(uid()); setCrashCount(0); };

  const goHome = () => { setScreen("home"); setDraft(null); setResult(null); setBadge(null); setError(null); startNewSession(); };

  async function submitTransfer(pin: string): Promise<string | null> {
    if (!draft) return "No transfer details";
    const fault = snap.demo.fault_mode;
    if (fault === "crash_not_submitted") {
      if (pin !== snap.demo.mpin_hint) return "Incorrect MPIN. Please try again.";
      await api.crash(sessionId, "PAYMENT_SUBMIT", draft);
      setCrashCount((c) => c + 1);
      setCrash({ mode: "not_submitted", count: crashCount + 1 });
      return null;
    }
    setScreen("processing");
    try {
      const t = await api.transfer(draft, pin, sessionId);
      if (fault === "crash_after_success") {
        await api.crash(sessionId, "PAYMENT_PROCESSING");
        setCrashCount(1);
        setCrash({ mode: "after_success", count: 1 });
        return null;
      }
      setResult(t);
      setScreen("result");
      return null;
    } catch (e) {
      setScreen("mpin");
      return e instanceof ApiError ? e.message : "Something went wrong";
    }
  }

  async function submitLimit(pin: string): Promise<string | null> {
    if (!limitOffer) return null;
    try {
      await api.raiseLimit(limitOffer.new_limit, pin);
    } catch (e) {
      return e instanceof ApiError ? e.message : "Something went wrong";
    }
    setDraft(limitOffer.draft);
    startNewSession();
    setBadge(`Daily limit raised to ${inr(limitOffer.new_limit)} – complete your transfer`);
    setLimitOffer(null);
    setMpinPurpose("transfer");
    setScreen("review");
    return null;
  }

  function reopenApp() {
    const c = crash;
    setCrash(null);
    setScreen("splash");
    window.setTimeout(async () => {
      if (c?.mode === "after_success" && c.count === 1) {
        await api.crash(sessionId, "TRANSFER_STATUS"); // crashes again while loading the status screen
        setCrash({ mode: "after_success", count: 2 });
        return;
      }
      if (c?.mode === "not_submitted" && c.count < 2 && draft) {
        setBadge("We restored your unsent transfer");
        setScreen("review");
        return;
      }
      setScreen("home");
      setBadge(null);
    }, 1100);
  }

  async function handleAction(n: Notification | null, action: NotificationAction | null) {
    setBanner(null);
    if (n && !n.read) api.markRead(n.id).catch(() => {});
    setCrash(null);
    if (!action) { setScreen("inbox"); return; }
    if (action.type === "RETRY_TRANSFER") {
      setDraft(action.payload.draft);
      startNewSession();
      setBadge("Details restored by NovaBank – just confirm with MPIN");
      setScreen("review");
    } else if (action.type === "RAISE_LIMIT") {
      setLimitOffer(action.payload);
      setScreen("limit");
    } else if (action.type === "VIEW_CERTIFICATE") {
      setCert(await api.certificate(action.payload.certificate_id));
      setScreen("certificate");
    } else if ((action.type === "TRACK_TRANSFER" || action.type === "VIEW_HISTORY") && action.payload.transfer_id) {
      openTrack(action.payload.transfer_id);
    } else {
      setScreen("history");
    }
  }

  return (
    <div className="relative mx-auto h-[760px] w-[372px] shrink-0 rounded-[52px] border border-white/10 bg-gradient-to-b from-zinc-700 to-zinc-900 p-[10px] shadow-2xl shadow-black/60">
      <div className="relative h-full w-full overflow-hidden rounded-[42px] bg-slate-50 text-slate-900">
        <StatusBar />
        <div className="absolute inset-x-0 bottom-0 top-9 flex flex-col">
          <AnimatePresence mode="wait">
            <motion.div key={screen} className="flex min-h-0 flex-1 flex-col"
              initial={{ opacity: 0, x: 14 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -14 }} transition={{ duration: 0.16 }}>
              {screen === "home" && <Home snap={snap} unread={unread} onSend={() => { startNewSession(); setScreen("payees"); }}
                onHistory={() => setScreen("history")} onInbox={() => setScreen("inbox")} onTrack={openTrack} />}
              {screen === "payees" && <Payees snap={snap} onBack={goHome}
                onPick={(id) => { setDraft({ payee_id: id, amount: 0, note: "", mode: "IMPS" }); setScreen("amount"); }} />}
              {screen === "amount" && draft && payee && <Amount snap={snap} draft={draft} payeeName={payee.name} payeeBank={payee.bank}
                onBack={() => setScreen("payees")} onNext={(d) => { setDraft(d); setScreen("review"); }} />}
              {screen === "review" && draft && payee && <Review draft={draft} payee={payee} badge={badge}
                onBack={() => { setBadge(null); setScreen("amount"); }} onPay={() => { setMpinPurpose("transfer"); setScreen("mpin"); }} />}
              {screen === "mpin" && <Mpin hint={snap.demo.mpin_hint}
                title={mpinPurpose === "transfer" ? `Pay ${inr(draft?.amount ?? 0)}` : `Raise limit to ${inr(limitOffer?.new_limit ?? 0)}`}
                subtitle={mpinPurpose === "transfer" ? `to ${payee?.name}` : "Self-service limit change"}
                onBack={() => setScreen(mpinPurpose === "transfer" ? "review" : "limit")}
                onSubmit={mpinPurpose === "transfer" ? submitTransfer : submitLimit} />}
              {screen === "processing" && <Processing bank={payee?.bank ?? ""} />}
              {screen === "result" && liveResult && <Result t={liveResult} onDone={goHome} onHistory={() => setScreen("history")} />}
              {screen === "history" && <HistoryScreen snap={snap} onBack={goHome} onTrack={openTrack} />}
              {screen === "track" && tracked && <TrackScreen t={tracked} onBack={() => setScreen("history")} />}
              {screen === "inbox" && <Inbox snap={snap} lang={lang} onBack={goHome} onAction={handleAction} />}
              {screen === "limit" && limitOffer && <LimitScreen snap={snap} offer={limitOffer} onBack={goHome}
                onConfirm={() => { setMpinPurpose("limit"); setScreen("mpin"); }} />}
              {screen === "certificate" && cert && <CertificateView cert={cert} onBack={goHome} />}
              {screen === "splash" && <Splash />}
            </motion.div>
          </AnimatePresence>
          {error && <div className="m-3 rounded-lg bg-rose-50 p-2 text-xs text-rose-700">{error}</div>}
        </div>

        <AnimatePresence>{crash && <CrashOverlay onReopen={reopenApp} />}</AnimatePresence>
        <AnimatePresence>
          {banner && <PushBanner n={banner} lang={lang} onTap={() => handleAction(banner, banner.action)} onClose={() => setBanner(null)} />}
        </AnimatePresence>
        <div className="pointer-events-none absolute bottom-2 left-1/2 h-1 w-28 -translate-x-1/2 rounded-full bg-slate-900/30" />
      </div>
    </div>
  );
}

/* ----------------------------------------------------------------- pieces */
function StatusBar() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 15000); return () => window.clearInterval(t); }, []);
  return (
    <div className="absolute inset-x-0 top-0 z-30 flex h-9 items-center justify-between px-7 text-[12px] font-semibold text-slate-800">
      <span>{now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false })}</span>
      <div className="absolute left-1/2 top-2 h-5 w-24 -translate-x-1/2 rounded-full bg-black" />
      <span className="flex items-center gap-1"><Signal size={13} /><Wifi size={13} /><BatteryFull size={15} /></span>
    </div>
  );
}

function Header({ title, onBack, right }: { title: string; onBack?: () => void; right?: React.ReactNode }) {
  return (
    <div className="flex items-center gap-2 border-b border-slate-200 bg-white px-4 py-3">
      {onBack && <button aria-label="Back" onClick={onBack} className="-ml-1 rounded-full p-1 hover:bg-slate-100"><ArrowLeft size={19} /></button>}
      <h2 className="flex-1 text-[15px] font-semibold">{title}</h2>
      {right}
    </div>
  );
}

function Avatar({ initials, tone = "indigo" }: { initials: string; tone?: string }) {
  const tones: Record<string, string> = { indigo: "bg-indigo-100 text-indigo-700", emerald: "bg-emerald-100 text-emerald-700", amber: "bg-amber-100 text-amber-700" };
  return <div className={`grid size-10 shrink-0 place-items-center rounded-full text-sm font-bold ${tones[tone]}`}>{initials}</div>;
}

function Home({ snap, unread, onSend, onHistory, onInbox, onTrack }: {
  snap: Snapshot; unread: number; onSend: () => void; onHistory: () => void; onInbox: () => void; onTrack: (id: string) => void;
}) {
  const [show, setShow] = useState(true);
  const recent = snap.ledger.slice(0, 6);
  const trackable = new Set(snap.transfers.map((x) => x.id));
  const openRefund = snap.transfers.find((x) => x.refund && (x.refund.status === "REQUESTED" || x.refund.status === "PROCESSING"));
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="bg-gradient-to-br from-indigo-700 via-indigo-600 to-violet-600 px-5 pb-6 pt-3 text-white">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="grid size-8 place-items-center rounded-lg bg-white/15"><Landmark size={17} /></div>
            <div><div className="text-[11px] text-indigo-100">Good afternoon</div><div className="text-[15px] font-semibold">{snap.customer.name.split(" ")[0]}</div></div>
          </div>
          <button aria-label="Notifications" onClick={onInbox} className="relative rounded-full bg-white/15 p-2">
            <Bell size={17} />
            {unread > 0 && <span className="absolute -right-0.5 -top-0.5 grid size-4 place-items-center rounded-full bg-rose-500 text-[9px] font-bold">{unread}</span>}
          </button>
        </div>
        <div className="mt-5 rounded-2xl bg-white/12 p-4 ring-1 ring-white/20 backdrop-blur">
          <div className="flex items-center justify-between text-[11px] text-indigo-100">
            <span>Savings · {snap.account.number_masked}</span>
            <button aria-label="Toggle balance" onClick={() => setShow(!show)}>{show ? <EyeOff size={14} /> : <Eye size={14} />}</button>
          </div>
          <motion.div key={snap.account.balance} initial={{ scale: 1.06 }} animate={{ scale: 1 }} className="mt-1 text-[28px] font-bold tracking-tight tabular">
            {show ? inr(snap.account.balance, { decimals: true }) : "₹ ••••••"}
          </motion.div>
          <div className="mt-1 text-[11px] text-indigo-100">Available balance</div>
        </div>
      </div>
      <div className="-mt-4 grid grid-cols-4 gap-2 rounded-t-3xl bg-slate-50 px-4 pt-5">
        <QuickAction icon={<Send size={18} />} label="Send Money" onClick={onSend} primary />
        <QuickAction icon={<History size={18} />} label="History" onClick={onHistory} />
        <QuickAction icon={<Bell size={18} />} label="Alerts" onClick={onInbox} />
        <QuickAction icon={<Receipt size={18} />} label="Bills" />
      </div>
      {openRefund?.refund && (
        <button onClick={() => onTrack(openRefund.id)}
          className="mx-4 mt-4 flex items-center gap-3 rounded-2xl bg-amber-50 p-3 text-left ring-1 ring-amber-200">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-amber-100 text-amber-700"><RotateCcw size={16} /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-[12.5px] font-semibold text-amber-900">
              {REFUND_STATUS[openRefund.refund.status].label} · {inr(openRefund.refund.amount)}
            </span>
            <span className="block text-[11px] text-amber-800/80">
              Ref {openRefund.refund.ticket_id} · expected by {dateShort(openRefund.refund.expected_by)}
            </span>
          </span>
          <span className="flex items-center text-[11.5px] font-semibold text-amber-800">Track<ChevronRight size={14} /></span>
        </button>
      )}
      <div className="mt-4 flex items-center justify-between px-5">
        <h3 className="text-[13px] font-semibold text-slate-700">Recent transactions</h3>
        <button onClick={onHistory} className="text-[12px] font-medium text-indigo-600">See all</button>
      </div>
      <div className="no-scrollbar mt-1 min-h-0 flex-1 overflow-y-auto px-3 pb-6">
        {recent.map((e) => <TxnRow key={e.id} e={e} onClick={e.transfer_id && trackable.has(e.transfer_id) ? () => onTrack(e.transfer_id!) : undefined} />)}
      </div>
    </div>
  );
}

function QuickAction({ icon, label, onClick, primary }: { icon: React.ReactNode; label: string; onClick?: () => void; primary?: boolean }) {
  return (
    <button onClick={onClick} disabled={!onClick} className="flex flex-col items-center gap-1.5 disabled:opacity-50">
      <span className={`grid size-12 place-items-center rounded-2xl ${primary ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/30" : "bg-white text-indigo-600 ring-1 ring-slate-200"}`}>{icon}</span>
      <span className="text-[10.5px] font-medium text-slate-600">{label}</span>
    </button>
  );
}

function TxnRow({ e, onClick }: { e: Snapshot["ledger"][number]; onClick?: () => void }) {
  const credit = e.type === "CREDIT";
  const reversal = e.category === "reversal";
  return (
    <div onClick={onClick} role={onClick ? "button" : undefined}
      className={`flex items-center gap-3 rounded-xl px-2 py-2.5 hover:bg-white ${onClick ? "cursor-pointer" : ""}`}>
      <div className={`grid size-9 place-items-center rounded-full ${reversal ? "bg-emerald-100 text-emerald-700" : credit ? "bg-emerald-50 text-emerald-600" : "bg-slate-100 text-slate-600"}`}>
        {credit ? <ArrowDownLeft size={16} /> : <ArrowUpRight size={16} />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-[13px] font-medium">{e.description}</div>
        <div className="text-[11px] text-slate-500">{dateShort(e.ts)} · {time(e.ts)}</div>
      </div>
      <div className={`text-[13px] font-semibold tabular ${credit ? "text-emerald-600" : "text-slate-800"}`}>{credit ? "+" : "−"}{inr(e.amount)}</div>
    </div>
  );
}

function Payees({ snap, onBack, onPick }: { snap: Snapshot; onBack: () => void; onPick: (id: string) => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Send Money" onBack={onBack} />
      <div className="px-4 pt-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Saved payees</div>
      <div className="flex-1 overflow-y-auto p-2">
        {snap.payees.map((p, i) => (
          <button key={p.id} onClick={() => onPick(p.id)} className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left hover:bg-white">
            <Avatar initials={p.initials} tone={["indigo", "emerald", "amber"][i % 3]} />
            <div className="min-w-0 flex-1">
              <div className="text-[14px] font-semibold">{p.name} <span className="font-normal text-slate-500">· {p.relation}</span></div>
              <div className="text-[11.5px] text-slate-500">{p.bank} · {p.account_masked}</div>
            </div>
            <ChevronRight size={17} className="text-slate-400" />
          </button>
        ))}
      </div>
    </div>
  );
}

function Amount({ snap, draft, payeeName, payeeBank, onBack, onNext }: { snap: Snapshot; draft: Draft; payeeName: string; payeeBank: string; onBack: () => void; onNext: (d: Draft) => void }) {
  const [amount, setAmount] = useState(draft.amount ? String(draft.amount) : "");
  const [note, setNote] = useState(draft.note);
  const [mode, setMode] = useState(draft.mode);
  const value = Number(amount) || 0;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title={`Pay ${payeeName}`} onBack={onBack} />
      <div className="flex-1 overflow-y-auto px-5 pt-6">
        <div className="text-center text-[12px] text-slate-500">{payeeBank}</div>
        <div className="mt-2 flex items-center justify-center gap-1">
          <span className="text-3xl font-semibold text-slate-400">₹</span>
          <input autoFocus inputMode="numeric" aria-label="Amount" value={amount}
            onChange={(e) => setAmount(e.target.value.replace(/[^\d]/g, "").slice(0, 8))}
            placeholder="0" className="w-48 bg-transparent text-center text-4xl font-bold tabular outline-none placeholder:text-slate-300" />
        </div>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {[500, 5000, 25000, 200000].map((a) => (
            <button key={a} onClick={() => setAmount(String(a))} className="rounded-full bg-white px-3 py-1.5 text-[12px] font-medium ring-1 ring-slate-200 hover:ring-indigo-300">{inr(a)}</button>
          ))}
        </div>
        <label className="mt-6 block text-[11px] font-semibold uppercase tracking-wide text-slate-500">Note</label>
        <input value={note} onChange={(e) => setNote(e.target.value.slice(0, 40))} placeholder="e.g. Lunch"
          className="mt-1 w-full rounded-xl bg-white px-3 py-2.5 text-[14px] ring-1 ring-slate-200 outline-none focus:ring-indigo-400" />
        <div className="mt-4 flex gap-2">
          {["IMPS", "UPI"].map((m) => (
            <button key={m} onClick={() => setMode(m)} className={`flex-1 rounded-xl py-2 text-[12px] font-semibold ring-1 ${mode === m ? "bg-indigo-50 text-indigo-700 ring-indigo-300" : "bg-white ring-slate-200"}`}>{m}</button>
          ))}
        </div>
        <div className="mt-4 rounded-xl bg-white p-3 text-[11.5px] text-slate-500 ring-1 ring-slate-200">
          Daily limit {inr(snap.account.daily_limit)} · used today {inr(snap.account.used_today)}
        </div>
      </div>
      <div className="p-4">
        <button disabled={value <= 0} onClick={() => onNext({ ...draft, amount: value, note: note.trim(), mode })}
          className="w-full rounded-2xl bg-indigo-600 py-3.5 text-[14px] font-semibold text-white shadow-lg shadow-indigo-600/25 disabled:bg-slate-300 disabled:shadow-none">
          Continue
        </button>
      </div>
    </div>
  );
}

function Review({ draft, payee, badge, onBack, onPay }: { draft: Draft; payee: Snapshot["payees"][number]; badge: string | null; onBack: () => void; onPay: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Review transfer" onBack={onBack} />
      <div className="flex-1 overflow-y-auto px-5 pt-4">
        {badge && (
          <div className="mb-3 flex items-start gap-2 rounded-xl bg-indigo-50 p-3 text-[12px] font-medium text-indigo-800 ring-1 ring-indigo-200">
            <Sparkles size={15} className="mt-0.5 shrink-0" />{badge}
          </div>
        )}
        <div className="rounded-2xl bg-white p-5 text-center ring-1 ring-slate-200">
          <Avatar initials={payee.initials} />
          <div className="mt-2 text-[15px] font-semibold">{payee.name}</div>
          <div className="text-[12px] text-slate-500">{payee.bank} · {payee.account_masked} · {payee.ifsc}</div>
          <div className="mt-4 text-3xl font-bold tabular">{inr(draft.amount)}</div>
          {draft.note && <div className="mt-1 text-[12px] text-slate-500">“{draft.note}”</div>}
        </div>
        <dl className="mt-4 space-y-2 text-[12.5px]">
          <Row k="From" v="Savings XXXX 1234" /><Row k="Mode" v={`${draft.mode} · Instant`} /><Row k="Charges" v="₹0" />
        </dl>
      </div>
      <div className="p-4">
        <button onClick={onPay} className="flex w-full items-center justify-center gap-2 rounded-2xl bg-indigo-600 py-3.5 text-[14px] font-semibold text-white shadow-lg shadow-indigo-600/25">
          <Lock size={15} /> Pay {inr(draft.amount)}
        </button>
      </div>
    </div>
  );
}

const Row = ({ k, v }: { k: string; v: string }) => (
  <div className="flex justify-between rounded-lg bg-white px-3 py-2 ring-1 ring-slate-200"><dt className="text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>
);

function Mpin({ title, subtitle, hint, onBack, onSubmit }: { title: string; subtitle: string; hint: string; onBack: () => void; onSubmit: (pin: string) => Promise<string | null> }) {
  const [pin, setPin] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (pin.length !== 4 || busy) return;
    setBusy(true);
    onSubmit(pin).then((e) => { if (e) setErr(e); setPin(""); setBusy(false); });
  }, [pin, busy, onSubmit]);
  const press = (d: string) => { setErr(null); setPin((p) => (p.length < 4 ? p + d : p)); };
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-white">
      <Header title="Enter MPIN" onBack={onBack} />
      <div className="flex flex-1 flex-col items-center pt-8">
        <ShieldCheck className="text-indigo-600" size={30} />
        <div className="mt-2 text-[16px] font-semibold">{title}</div>
        <div className="text-[12px] text-slate-500">{subtitle}</div>
        <div className={`mt-6 flex gap-4 ${err ? "shake" : ""}`}>
          {[0, 1, 2, 3].map((i) => <span key={i} className={`size-3.5 rounded-full ${i < pin.length ? "bg-indigo-600" : "bg-slate-200"}`} />)}
        </div>
        <div className="mt-3 h-4 text-[12px] text-rose-600">{err}</div>
        <div className="mt-1 text-[11px] text-slate-400">Demo MPIN: {hint}</div>
      </div>
      <div className="grid grid-cols-3 gap-2 px-8 pb-8">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "del"].map((k) =>
          k === "" ? <span key="blank" /> : (
            <button key={k} disabled={busy} aria-label={k === "del" ? "Delete" : k}
              onClick={() => (k === "del" ? setPin((p) => p.slice(0, -1)) : press(k))}
              className="grid h-14 place-items-center rounded-2xl text-xl font-semibold hover:bg-slate-100 active:bg-slate-200">
              {k === "del" ? <Delete size={20} /> : k}
            </button>
          ))}
      </div>
    </div>
  );
}

function Processing({ bank }: { bank: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 bg-white">
      <Loader2 className="animate-spin text-indigo-600" size={44} />
      <div className="text-[15px] font-semibold">Processing your transfer…</div>
      <div className="text-[12px] text-slate-500">Contacting {bank || "beneficiary bank"} · please don’t close the app</div>
    </div>
  );
}

function Result({ t, onDone, onHistory }: { t: Transfer; onDone: () => void; onHistory: () => void }) {
  const cfg = {
    SUCCESS: { icon: <CheckCircle2 size={56} />, color: "text-emerald-600", bg: "bg-emerald-50", title: "Transfer successful", msg: `${inr(t.amount)} sent to ${t.payee_name}` },
    FAILED: { icon: <XCircle size={56} />, color: "text-rose-600", bg: "bg-rose-50", title: "Transaction failed", msg: "If money was debited, it will be refunded." },
    REVERSED: { icon: <XCircle size={56} />, color: "text-rose-600", bg: "bg-rose-50", title: "Transaction failed", msg: "Amount refunded." },
    PENDING: { icon: <Clock3 size={56} />, color: "text-amber-600", bg: "bg-amber-50", title: "Transfer pending", msg: "Awaiting confirmation from the bank network." },
    DECLINED: { icon: <AlertTriangle size={56} />, color: "text-rose-600", bg: "bg-rose-50", title: "Transfer declined",
      msg: t.decline_code === "LIMIT_EXCEEDED" ? "This amount is above your daily transfer limit." : t.decline_code === "INSUFFICIENT_FUNDS" ? "Insufficient balance." : "Declined by bank." },
  }[t.status as "SUCCESS"] ?? { icon: <Clock3 size={56} />, color: "text-slate-600", bg: "bg-slate-50", title: t.status, msg: "" };
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-white">
      <div className={`no-scrollbar min-h-0 flex-1 overflow-y-auto px-5 pb-4 pt-6 ${cfg.bg}`}>
        <div className="flex flex-col items-center text-center">
          <motion.div initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 16 }} className={cfg.color}>{cfg.icon}</motion.div>
          <div className="mt-2 text-[19px] font-bold">{cfg.title}</div>
          <div className="mt-1 text-[13px] text-slate-600">{cfg.msg}</div>
        </div>
        <div className="mt-4 space-y-1.5 rounded-2xl bg-white p-4 text-left text-[12px] ring-1 ring-slate-200">
          <div className="flex justify-between"><span className="text-slate-500">To</span><span className="font-medium">{t.payee_name} · {t.payee_bank}</span></div>
          <div className="flex justify-between"><span className="text-slate-500">Amount</span><span className="font-medium">{inr(t.amount)}</span></div>
          <div className="flex justify-between"><span className="text-slate-500">Ref (RRN)</span><span className="font-mono">{t.rrn}</span></div>
          <div className="flex justify-between"><span className="text-slate-500">Time</span><span>{time(t.created_at)}</span></div>
        </div>
        <TrackCards t={t} />
      </div>
      <div className="flex gap-2 p-4">
        <button onClick={onHistory} className="flex-1 rounded-2xl py-3 text-[13px] font-semibold ring-1 ring-slate-200">History</button>
        <button onClick={onDone} className="flex-1 rounded-2xl bg-indigo-600 py-3 text-[13px] font-semibold text-white">Done</button>
      </div>
    </div>
  );
}

const TONE = { good: "bg-emerald-50 text-emerald-700", bad: "bg-rose-50 text-rose-700", wait: "bg-amber-50 text-amber-700" };

function Pill({ s }: { s: { label: string; tone: keyof typeof TONE } }) {
  return <span className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${TONE[s.tone]}`}>{s.label}</span>;
}

/** Payment tracker + refund tracker (with the steps still to come). */
function TrackCards({ t }: { t: Transfer }) {
  const r = t.refund;
  return (
    <>
      <div className="mt-3 rounded-2xl bg-white p-4 ring-1 ring-slate-200">
        <div className="mb-3 flex items-center justify-between">
          <span className="text-[12px] font-semibold uppercase tracking-wide text-slate-500">Payment status</span>
          <Pill s={TRANSFER_STATUS[t.status]} />
        </div>
        <Tracker steps={t.timeline} />
      </div>
      {r && (
        <div className="mt-3 rounded-2xl bg-white p-4 ring-1 ring-slate-200">
          <div className="mb-1 flex items-center justify-between">
            <span className="text-[12px] font-semibold uppercase tracking-wide text-slate-500">Refund status</span>
            <Pill s={REFUND_STATUS[r.status]} />
          </div>
          <div className="mb-3 text-[11.5px] text-slate-500">
            {inr(r.amount)} · Ref {r.ticket_id}
            {(r.status === "REQUESTED" || r.status === "PROCESSING") && <> · expected by {dateShort(r.expected_by)}</>}
          </div>
          <Tracker steps={refundSteps(r)} />
          {r.status === "REJECTED" && (
            <div className="mt-3 rounded-xl bg-rose-50 p-2.5 text-[11.5px] text-rose-700">
              Please contact your branch or call NovaBank with Ref {r.ticket_id}.
            </div>
          )}
        </div>
      )}
    </>
  );
}

function TrackScreen({ t, onBack }: { t: Transfer; onBack: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Track payment" onBack={onBack} />
      <div className="no-scrollbar flex-1 overflow-y-auto px-4 pb-6 pt-3">
        <div className="rounded-2xl bg-white p-4 ring-1 ring-slate-200">
          <div className="flex items-baseline justify-between">
            <span className="text-[22px] font-bold tabular">{inr(t.amount)}</span>
            <Pill s={TRANSFER_STATUS[t.status]} />
          </div>
          <div className="mt-0.5 text-[12.5px] text-slate-600">to {t.payee_name} · {t.payee_bank} {t.payee_account}</div>
          <div className="mt-2 text-[11px] text-slate-500">{dateShort(t.created_at)} · {time(t.created_at)} · {t.mode} · RRN <span className="font-mono">{t.rrn}</span></div>
        </div>
        <TrackCards t={t} />
      </div>
    </div>
  );
}

function HistoryScreen({ snap, onBack, onTrack }: { snap: Snapshot; onBack: () => void; onTrack: (id: string) => void }) {
  const trackable = new Set(snap.transfers.map((x) => x.id));
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Transaction history" onBack={onBack} />
      <div className="no-scrollbar flex-1 overflow-y-auto px-3 py-2">
        {snap.transfers.length > 0 && (
          <>
            <div className="px-2 pb-1 pt-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Track payments &amp; refunds</div>
            {snap.transfers.map((x) => (
              <button key={x.id} onClick={() => onTrack(x.id)} className="flex w-full items-center gap-3 rounded-xl px-2 py-2.5 text-left hover:bg-white">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium">{inr(x.amount)} to {x.payee_name}</div>
                  <div className="mt-0.5 flex flex-wrap gap-1">
                    <Pill s={TRANSFER_STATUS[x.status]} />
                    {x.refund && <Pill s={REFUND_STATUS[x.refund.status]} />}
                  </div>
                </div>
                <ChevronRight size={16} className="text-slate-400" />
              </button>
            ))}
            <div className="mx-2 my-2 border-t border-slate-200" />
          </>
        )}
        {snap.ledger.map((e) => <TxnRow key={e.id} e={e} onClick={e.transfer_id && trackable.has(e.transfer_id) ? () => onTrack(e.transfer_id!) : undefined} />)}
      </div>
    </div>
  );
}

function Inbox({ snap, lang, onBack, onAction }: { snap: Snapshot; lang: "en" | "hi"; onBack: () => void; onAction: (n: Notification, a: NotificationAction | null) => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Alerts" onBack={onBack} />
      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {snap.notifications.length === 0 && <div className="mt-16 text-center text-[13px] text-slate-400">No alerts yet</div>}
        {snap.notifications.map((n) => (
          <div key={n.id} className={`rounded-2xl bg-white p-3.5 ring-1 ${n.read ? "ring-slate-200" : "ring-indigo-300"}`}>
            <div className="flex items-center gap-2 text-[11px] text-slate-500">
              <Sparkles size={12} className="text-indigo-500" /> Proactive alert · {time(n.ts)}
            </div>
            <div className="mt-1 text-[13.5px] font-semibold">{lang === "hi" ? n.title_hi : n.title_en}</div>
            <div className="mt-0.5 text-[12.5px] leading-snug text-slate-600">{lang === "hi" ? n.body_hi : n.body_en}</div>
            {n.action && (
              <button onClick={() => onAction(n, n.action)} className="mt-2.5 rounded-xl bg-indigo-600 px-3 py-2 text-[12px] font-semibold text-white">{n.action.label}</button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function LimitScreen({ snap, offer, onBack, onConfirm }: { snap: Snapshot; offer: { new_limit: number; draft: Draft }; onBack: () => void; onConfirm: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Daily transfer limit" onBack={onBack} />
      <div className="flex-1 px-5 pt-6">
        <div className="rounded-2xl bg-white p-5 ring-1 ring-slate-200">
          <div className="text-[12px] text-slate-500">Current daily limit</div>
          <div className="text-xl font-bold tabular">{inr(snap.account.daily_limit)}</div>
          <div className="mt-4 text-[12px] text-slate-500">New daily limit</div>
          <div className="text-3xl font-bold text-indigo-700 tabular">{inr(offer.new_limit)}</div>
          <div className="mt-3 text-[12px] text-slate-500">Then we’ll take you straight back to your {inr(offer.draft.amount)} transfer.</div>
        </div>
        <div className="mt-3 flex items-start gap-2 text-[11.5px] text-slate-500"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-emerald-600" />Protected by MPIN. You can lower it anytime.</div>
      </div>
      <div className="p-4">
        <button onClick={onConfirm} className="w-full rounded-2xl bg-indigo-600 py-3.5 text-[14px] font-semibold text-white">Confirm with MPIN</button>
      </div>
    </div>
  );
}

function CertificateView({ cert, onBack }: { cert: Certificate; onBack: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header title="Interest certificate" onBack={onBack} />
      <div className="flex-1 overflow-y-auto p-4">
        <div className="rounded-2xl bg-white p-5 text-[12px] ring-1 ring-slate-200">
          <div className="flex items-center gap-2 border-b border-slate-200 pb-3">
            <div className="grid size-9 place-items-center rounded-lg bg-indigo-600 text-white"><Landmark size={17} /></div>
            <div><div className="text-[14px] font-bold">{cert.bank}</div><div className="text-slate-500">{cert.branch}</div></div>
            <FileText className="ml-auto text-slate-400" size={18} />
          </div>
          <div className="mt-3 text-[13px] font-semibold">Interest Certificate · {cert.quarter}</div>
          <dl className="mt-3 space-y-1.5">
            {[["Name", cert.customer_name], ["PAN", cert.pan], ["Deposit", `${cert.deposit_type} · ${cert.deposit_id}`],
              ["Principal", inr(cert.principal)], ["Rate", `${cert.rate}% p.a.`], ["Interest earned", inr(cert.interest, { decimals: true })],
              ["TDS deducted", inr(cert.tds, { decimals: true })], ["Net interest", inr(cert.net_interest, { decimals: true })]].map(([k, v]) => (
              <div key={k} className="flex justify-between"><dt className="text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>
            ))}
          </dl>
          <div className="mt-4 rounded-lg bg-slate-50 p-2.5 text-[11px] text-slate-500">Use this for ITR filing. TDS (if any) also appears in Form 26AS / Form 16A.</div>
        </div>
      </div>
    </div>
  );
}

function Splash() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center bg-gradient-to-br from-indigo-700 to-violet-600 text-white">
      <motion.div initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="grid size-16 place-items-center rounded-2xl bg-white/15"><Landmark size={32} /></motion.div>
      <div className="mt-3 text-lg font-bold">NovaBank</div>
    </div>
  );
}

function CrashOverlay({ onReopen }: { onReopen: () => void }) {
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 z-40 grid place-items-center bg-slate-900/80 px-8">
      <motion.div initial={{ scale: 0.9 }} animate={{ scale: 1 }} className="w-full rounded-3xl bg-white p-5 text-slate-900 shadow-2xl">
        <div className="flex items-center gap-2 text-[15px] font-semibold"><AlertTriangle size={18} className="text-amber-500" />NovaBank keeps stopping</div>
        <p className="mt-2 text-[12.5px] text-slate-600">The app closed unexpectedly.</p>
        <button onClick={onReopen} className="mt-4 w-full rounded-xl bg-slate-100 py-2.5 text-[13px] font-semibold hover:bg-slate-200">Reopen app</button>
      </motion.div>
    </motion.div>
  );
}

function PushBanner({ n, lang, onTap, onClose }: { n: Notification; lang: "en" | "hi"; onTap: () => void; onClose: () => void }) {
  return (
    <motion.div initial={{ y: -140, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -140, opacity: 0 }}
      transition={{ type: "spring", stiffness: 300, damping: 26 }} className="absolute inset-x-2.5 top-10 z-50">
      <div role="button" tabIndex={0} onClick={onTap} onKeyDown={(e) => e.key === "Enter" && onTap()}
        className="cursor-pointer rounded-[22px] bg-white/95 p-3.5 shadow-2xl shadow-black/30 ring-1 ring-black/5 backdrop-blur">
        <div className="flex items-center gap-2 text-[11px] text-slate-500">
          <span className="grid size-5 place-items-center rounded-md bg-indigo-600 text-white"><Landmark size={11} /></span>
          <span className="font-semibold text-slate-700">NovaBank</span><span>· now</span>
          <button aria-label="Dismiss" onClick={(e) => { e.stopPropagation(); onClose(); }} className="ml-auto px-1 text-slate-400">✕</button>
        </div>
        <div className="mt-1.5 text-[13.5px] font-semibold leading-tight">{lang === "hi" ? n.title_hi : n.title_en}</div>
        <div className="mt-0.5 text-[12.5px] leading-snug text-slate-600">{lang === "hi" ? n.body_hi : n.body_en}</div>
        {n.action && <div className="mt-2 inline-flex rounded-lg bg-indigo-600 px-2.5 py-1.5 text-[11.5px] font-semibold text-white">{n.action.label}</div>}
      </div>
    </motion.div>
  );
}
