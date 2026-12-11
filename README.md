# NovaBank · Proactive Service AI (demo)

End-to-end demo of the **Pre-Emptive Service Requests** use case (category A.2, Self-Service via Digital Channels).
A customer sends money. When something goes wrong, a team of AI agents **detects** it, **works out what really
happened**, **fixes it or offers a fix**, and **tells the customer first**, before they complain.

> NovaBank, Bharat Bank, Metro Bank and all customers are fictional. All data is synthetic.

## Documentation map

New to the project? Read in this order: this README → [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) → [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md) → [BUSINESS_RULES.md](BUSINESS_RULES.md).

| File | What's in it |
|---|---|
| [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) | Every folder and file, and "where do I change…?" |
| [BUSINESS_RULES.md](BUSINESS_RULES.md) | Rules the code must keep: no auto-refunds, ₹50,000 manager approval, message guardrails |
| [GLOSSARY.md](GLOSSARY.md) | Banking terms (RRN, IMPS, CBS…) and project terms (incident, verdict, fault mode…) |
| [CLAUDE.md](CLAUDE.md) | Short brief for Claude Code: commands, rules not to break, gotchas |
| **Backend** | |
| [backend/README.md](backend/README.md) | Setup, run, every `.env` setting, Groq rate limits, troubleshooting |
| [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md) | How a transfer flows through engine → event bus → agents → UI |
| [backend/AGENTS.md](backend/AGENTS.md) | The six agents, their rules, and how to add a new scenario |
| [backend/API.md](backend/API.md) | REST endpoints, error codes, WebSocket messages |
| [backend/TESTING.md](backend/TESTING.md) | Offline tests and the live Groq check |
| **Frontend** | |
| [frontend/README.md](frontend/README.md) | Setup, scripts, layout, conventions |
| [frontend/COMPONENTS.md](frontend/COMPONENTS.md) | What each screen and panel does |
| [frontend/STATE_AND_API.md](frontend/STATE_AND_API.md) | Snapshot + WebSocket data flow, `api.ts`, `types.ts` |

---

## 1. Run it

**Prerequisites:** Python 3.11+ and Node.js 18+.

1. Create **`backend\.env`** with your Groq key:
   ```
   GROQ_API_KEY=gsk_...
   GROQ_MODEL=openai/gpt-oss-120b
   ```
   All other settings are listed in [backend/README.md](backend/README.md). Without a key, the demo still runs, using rule-based reasoning.
2. Double-click **`start.bat`**. It installs everything on first run, starts both servers and opens
   **http://localhost:5173**.
3. Open **Presenter** (top right, or `Ctrl + Shift + P`) to arm scenarios. Press **Reset demo** before each pitch.

Manual start (two terminals):
```
cd backend  &&  .venv\Scripts\python -m uvicorn app.main:app --port 8000
cd frontend &&  npm run dev
```

## 2. What's on screen

| Area | Shows |
|---|---|
| **Phone** (left) | Priya's NovaBank app: the full transfer journey (payee → amount → review → MPIN → result), history, alerts, push banners and an app crash dialog. Every transfer has a live **payment tracker** (initiated → debited → sent → credited / failed / processing). A failed one also gets a **refund tracker** (requested → approved → processing → credited, or not approved with the reason). Open a tracker from the result screen, History, the "Refund in progress" card on Home, or a refund alert's **Track refund** button. |
| **AI Agent Console** (centre) | Live pipeline Detection → Reasoning → Action → Ticket → Notification, with the AI's verdict, confidence, reasoning, tool calls, safety checks and the message it wrote (English + Hindi). |
| **Receiver / Ledger / Service tickets** (right) | Money arriving (or not) at Rahul's bank; Priya's core-banking ledger in real time (duplicate RRNs flagged, refunds in green); failure tickets with the full transaction record, the refund tracker and the bank timeline. A **Staff / Manager** switch changes who is acting. |
| **Bank operations** tab | Full-width staff queue or manager approvals, with summary tiles (refunds to initiate, waiting for manager, processing, refunded / awaiting approval, approved, rejected, oldest open ticket). |
| **Impact dashboard** and **Before vs after** tabs | *Currently hidden* (commented out in [frontend/src/App.tsx](frontend/src/App.tsx)). Dashboard: issues caught, auto-resolved, false alarms prevented, time-to-notify, money restored, estimated savings, ROI projection, AI decision audit log. Before vs after: today's multi-day complaint journey vs the few-second AI journey. |

## 3. Pitch script (about 10 minutes)

Arm each scenario in the Presenter panel, then act on the phone. Leave **~30 s between scenarios** (see §5).

| # | Arm | Do on the phone | What the audience sees |
|---|---|---|---|
| 1 | Normal | Send ₹5,000 to Rahul | Success. AI monitors and **stays silent** |
| 2 | Double debit | Send ₹5,000; then **Initiate refund** on the ticket | Two debits with the same RRN → AI confirms duplicate → P1 refund ticket OPEN with full transaction details → push "extra ₹5,000 will be refunded within 3-5 working days, Ref TKT-…" → bank employee initiates refund → push "refund credited" |
| 3 | Debited, not credited | Send ₹5,000; then **Initiate refund** on the ticket | "Transaction failed", money gone → AI raises refund ticket → push "will be refunded within 3-5 working days, Ref TKT-…" → bank employee initiates refund → push "refund started" → a few seconds later "refund credited" (the phone's tracker moves step by step) |
| 3b | Debited, not credited | Send ₹60,000; switch to **Manager** | Refund above ₹50,000 → staff see "Waiting for manager approval" → manager **Approve & initiate refund**, or **Reject** with a reason → the customer gets the reason on the phone |
| 4a | App crash ×2 (never sent) | Send ₹5,000 → crash → Reopen → Pay → crash → Reopen | AI **checks status first**: nothing sent → push "Retry?" → tap → pre-filled → MPIN → success |
| 4b | App crash ×2 (it went through) | Send ₹5,000 → crash → Reopen (crash) → Reopen | Status = SUCCESS → push "Your transfer was successful, no need to resend" (prevents double payment) |
| 5 | Limit exceeded (Normal) | Send ₹2,00,000 to Rahul | Declined → push "Raise limit?" → tap → MPIN → straight back to the transfer → success |
| 6 | Looks like a duplicate (Normal) | Send ₹500 "Lunch", then ₹500 "Movie" | AI reads her history and judges it legitimate → **no alert** ("false alarm prevented") |
| 7 | Pending | Send ₹5,000 and wait ~12 s | "Processing, don't retry" → automatic "completed" follow-up |
| 8 | Quarter-end (**Fast-forward** button) | n/a | Quarter-end interest certificates generated and sent; open it from the phone alert |

If the hidden tabs are turned back on, finish on **Impact dashboard** (numbers + ROI slider), then **Before vs after**.

Use the language toggle in the Presenter panel to show the Hindi messages on the phone.

## 4. How it works (short version)

```
Phone app ──POST /api/transfers────▶ Transfer engine (state machine, fault injection, idempotency)
          ──POST /api/telemetry/crash▶ Crash telemetry
                                          │ events
                                          ▼
                                     Event bus ──▶ ① Detection Agent    rules, instant
                                                   ② Reasoning Agent    Groq gpt-oss-120b + investigation tools
                                                   ③ Action Agent       rules verify (agents never move money)
                                                   ④ Ticket Agent       failures only: OPEN ticket, staff initiate the refund
                                                   ⑤ Notification Agent AI-written EN+HI message, guard-railed
                                                   ⑥ Anticipation Agent quarter-end certificates
UI ◀── WebSocket: every agent step, push notifications, ledger/receiver/ticket updates
```

- **Reasoning never breaks the demo:** Groq with tools → if that glitches, Groq over pre-gathered evidence → if Groq is unreachable or rate-limited, deterministic rules. The console says which one ran.
- **Agents never refund.** They verify, raise a ticket and tell the customer "3-5 working days". A bank employee initiates the refund; above ₹50,000 only the branch manager can approve or reject.

Details: [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md), [backend/AGENTS.md](backend/AGENTS.md), [BUSINESS_RULES.md](BUSINESS_RULES.md).

## 5. Before the pitch

```
cd backend
.venv\Scripts\python -m pytest -q                 # 20 tests, offline
.venv\Scripts\python scripts\check_scenarios.py   # all scenarios on live Groq (~5 min)
```

**Groq rate limits:** the free tier allows about **8,000 tokens/minute** for gpt-oss-120b. One incident uses roughly
2–7k tokens, so leave ~30 s between scenarios. If you hit the limit, that incident is handled by rules and the
console labels it. For a customer pitch, upgrading to Groq's paid Developer tier removes this concern.

More in [backend/TESTING.md](backend/TESTING.md) and [backend/README.md](backend/README.md).

## 6. Path to production (talking points)

- Replace the mock engine with adapters for core banking (CBS), payment switch / NPCI, app telemetry
  (e.g. Crashlytics) and ticketing (ServiceNow / Salesforce / Freshdesk); the agents stay the same.
- gpt-oss-120b is open-weight, so it can be hosted **on-premises / in the bank's private cloud**, keeping customer
  data inside the bank.
- Event bus → Kafka / Redis Streams; in-memory store → the bank's databases; add real login and role checks for
  staff/manager, plus consent and DND checks per channel.
- Open issues to settle first (RBI T+1 timelines, TRAI DLT SMS templates): see [BUSINESS_RULES.md](BUSINESS_RULES.md) §11.
