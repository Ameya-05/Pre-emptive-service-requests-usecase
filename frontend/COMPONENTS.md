# Components

What each part of the page shows, what data it reads and which backend calls it makes. Files are in [src/components/](src/components/). Every component receives the current `snap` (snapshot) from [App.tsx](src/App.tsx). See [STATE_AND_API.md](STATE_AND_API.md) for where it comes from.

| Component | Shown in | One line |
|---|---|---|
| [App.tsx](src/App.tsx) | Always | Top bar, tabs, layout, Staff/Manager role, Presenter shortcut |
| [PhoneApp.tsx](src/components/PhoneApp.tsx) | Live demo (left) | Priya's banking app |
| [AgentConsole.tsx](src/components/AgentConsole.tsx) | Live demo (centre) | The agents working, step by step |
| [SidePanels.tsx](src/components/SidePanels.tsx) | Live demo (right) | Receiver, ledger, tickets |
| [BankOps.tsx](src/components/BankOps.tsx) | Bank operations tab | Full-width staff queue or manager approvals |
| [Tracker.tsx](src/components/Tracker.tsx) | Phone + ticket cards | Step-by-step payment/refund tracker |
| [PresenterPanel.tsx](src/components/PresenterPanel.tsx) | Slide-in drawer | Demo controls for the presenter |
| [Dashboard.tsx](src/components/Dashboard.tsx) | *Hidden tab* | Impact numbers and ROI calculator |
| [BeforeAfter.tsx](src/components/BeforeAfter.tsx) | *Hidden tab* | Today's complaint journey vs the AI journey |

---

## App.tsx

- Calls `useLive()` to get `snap`, `connected`, `incoming` (new push notification) and `resetTick`.
- Shows a "Connecting…" screen until the first snapshot arrives.
- Holds the **`role`** state (`"staff"` or `"manager"`). The live ticket board and the Bank operations tab share it, so switching in one place switches both.
- The `tabs` array controls which tabs appear. `impact` and `compare` are commented out; uncomment them to bring the Impact dashboard and Before vs after back.
- Shows an amber banner if `snap.backend_outdated` is true (an old backend is running).
- **Ctrl + Shift + P** toggles the Presenter panel; **Esc** closes it.

## PhoneApp.tsx: the customer's app

A phone-shaped frame (372 × 760 px) with its own screen navigation. The phone keeps **UI state only** (which screen, the draft transfer, the session ID). Balances, history and trackers always come from `snap`.

**Screens** (`Screen` type): `home` · `payees` · `amount` · `review` · `mpin` · `processing` · `result` · `history` · `inbox` · `track` · `limit` · `certificate` · `splash`

**Transfer flow:** Home → Payees → Amount → Review → MPIN → Processing → Result. `submitTransfer()` calls `api.transfer()` with a fresh `idempotency_key` and the current `sessionId`.

**Crash scenarios** (based on `snap.demo.fault_mode`):

| Fault | What the phone does |
|---|---|
| `crash_not_submitted` | After a correct MPIN it **does not** send the transfer. It reports a crash (`api.crash(..., "PAYMENT_SUBMIT", draft)`) and shows the crash dialog. On **Reopen** after the first crash, it restores the draft on Review. The second crash triggers the AI. |
| `crash_after_success` | Sends the transfer normally, **then** reports a crash on `PAYMENT_PROCESSING`. **Reopen** crashes again on `TRANSFER_STATUS`, which is the second crash and triggers the AI. |

A new `sessionId` starts on Home, after a reset, and when a retry or limit offer is accepted.

**Push notifications:** when `incoming` changes, a `PushBanner` appears for 12 seconds. Tapping it (or a button in the Inbox) calls `handleAction()`:

| Action type | Result |
|---|---|
| `RETRY_TRANSFER` | Loads the saved draft into Review ("just confirm with MPIN") |
| `RAISE_LIMIT` | Opens the limit screen → MPIN → `api.raiseLimit()` → back to Review to finish the transfer |
| `VIEW_CERTIFICATE` | Loads `api.certificate()` and shows it |
| `TRACK_TRANSFER` / `VIEW_HISTORY` | Opens the tracker for that transfer |
| none | Opens the Inbox |

**Trackers:** the Result, History, Track screens and the Home "Refund in progress" card all read the **live** transfer from `snap.transfers`, so they move as the bank acts.

**Reset:** when `resetTick` changes (Presenter → Reset demo), all phone state is cleared.

**Language:** text from notifications uses `_hi` fields when `snap.demo.language === "hi"`.

## AgentConsole.tsx: the AI at work

- **Incident chips** across the top: the last 10 incidents. The newest is selected automatically.
- **Pipeline:** five step cards (Detection → Reasoning → Action → Ticket → Notification), coloured by status (`pending`, `running`, `done`, `skipped`, `warning`, `failed`).
- **ReasoningDetail:** verdict, confidence, reasoning, evidence, each tool call with its result, the engine (Groq or rules) and any fallback reason.
- **MessageBubble:** the English and Hindi message sent, and whether it came from the AI or a template (plus `guard_note` if a draft was rejected).
- **Outcome badge:** Resolved, Refund ticket raised, Watching, Escalated, False alarm prevented, Error.
- **ActivityFeed** (bottom): every event the monitor saw, flagged or not.
- **`EngineBadge`** (exported): shows "Groq gpt-oss-120b" or "Rule engine". It is used in the Presenter panel; the header copy is commented out.

The console updates live from WebSocket `incident` messages, without waiting for a full refresh.

## SidePanels.tsx: receiver, ledger, tickets

| Export | What it shows |
|---|---|
| `ReceiverPanel` | Rahul's account at Bharat Bank: balance and money arriving (or not) |
| `LedgerPanel` | Priya's **today-only** ledger. Debits sharing an RRN get a **"Same RRN"** warning; refunds get a green **"Reversal"** tag |
| `TicketBoard` | Ticket list for the current role, with an "N open" count and the `RoleSwitch` |
| `TicketCard` | One ticket (also used by BankOps), described below |
| `RoleSwitch` | Staff / Manager toggle |
| `visibleTickets(snap, role)` | Manager sees only tickets above the threshold; staff see all |
| `STAFF_NAME` | Demo identities: "Ravi Kumar (Ops staff)", "Anita Desai (Branch manager)" |

**TicketCard** shows:
- priority, ID, category and a status badge (*OPEN · refund to initiate*, *AWAITING MANAGER APPROVAL*, *REFUND PROCESSING*, *REFUNDED*, *REJECTED by manager*, *CLOSED*);
- the transaction record: amount, Txn ID, RRN, mode, from/to, times debited, receiver credits, refunded, still owed, approval level;
- the refund tracker ("what the customer sees") with its due date;
- the AI summary, next steps and full bank timeline (expandable).

Buttons depend on role and state:

| Button | Shown when | Calls |
|---|---|---|
| **Initiate refund** / **Approve & initiate refund** | Refund is `REQUESTED` and (level is staff **or** role is manager) | `api.initiateRefund` |
| **Reject** → reason box → **Confirm rejection** | Refund is `REQUESTED` and role is manager | `api.rejectRefund` |
| **Close ticket** | Ticket has no refund | `api.closeTicket` |

Errors from the backend (e.g. 403 `MANAGER_APPROVAL_REQUIRED`) appear under the buttons.

## BankOps.tsx: Bank operations tab

A full-width view of the same tickets, signed in as `STAFF_NAME[role]`. Open tickets come first. The summary tiles depend on the role:

| Staff tiles | Manager tiles |
|---|---|
| Refunds to initiate (≤ ₹50,000) | Awaiting your approval |
| Waiting for manager (> ₹50,000) | Amount awaiting approval |
| Processing | Approved by you |
| Refunded (₹ total) | Rejected |

It also shows the age of the oldest open ticket. Each ticket is a `TicketCard`.

## Tracker.tsx: payment and refund tracker

- `Tracker({ steps, theme })` draws a vertical timeline. Step states are `done` ✓, `failed` ✕, `pending` (clock) and `upcoming` (empty circle). `theme` is `light` (phone) or `dark` (bank screens).
- `refundSteps(refund)` adds the steps still to come (approve → processing → credited), so the customer sees the whole road ahead.
- `TRANSFER_STATUS` and `REFUND_STATUS` map statuses to labels and colours ("Failed · refunded", "Refund processing", …).

The steps themselves come from the backend (`transfer.timeline`, `refund.timeline`).

## PresenterPanel.tsx: demo controls

A drawer for the presenter (the audience shouldn't see it).

- **Next transfer:** the currently armed fault.
- **Scenario list** (`SCENARIOS`): each has **Arm** (calls `api.setFault`) plus "Do" and "Say" notes for the presenter. Scenarios: 1 Normal, 2 Double debit, 3 Debited not credited, 4a/4b App crash, 5 Limit exceeded, 6 Look-alike duplicate, 7 Pending.
- **Quarter-end outreach → Fast-forward:** `api.quarterEnd()`.
- **Phone language** EN ⇄ हिंदी: `api.setLanguage()`.
- **Reset demo:** `api.reset()`.
- **AI engine** status, last error and **Test Groq connection** (`api.llmCheck()`).

To add a scenario, add an object to `SCENARIOS` with `id`, `title`, `fault`, `doThis` and `say`. Backend steps are in [../backend/AGENTS.md](../backend/AGENTS.md) ("Adding a new scenario").

## Dashboard.tsx (hidden tab)

Impact numbers from `snap.metrics`: issues detected, auto-resolved, refund tickets, escalated, false alarms prevented, average seconds to notify, money restored, estimated savings. It also has charts (recharts), an **ROI calculator** with sliders to scale the savings to a prospect bank's size, and the AI decision audit log. The savings use the illustrative assumptions in `backend/.env` (`COST_PER_COMPLAINT_INR`, …).

## BeforeAfter.tsx (hidden tab)

A static animated comparison: today's multi-day complaint journey vs the few-second AI journey. It uses no backend data.

---

## Adding a new panel or tab

1. Create `src/components/MyPanel.tsx` that takes `{ snap }: { snap: Snapshot }`.
2. Read only from `snap`. Call the backend only through `api.*`.
3. Place it in [App.tsx](src/App.tsx) (inside the Live demo grid, or as a new entry in `tabs` plus a `{tab === "x" && <MyPanel snap={snap} />}` line).
4. If it needs new data, add it to the backend snapshot (`snapshot()` in [../backend/app/main.py](../backend/app/main.py)) and to `Snapshot` in [src/types.ts](src/types.ts).
5. Run `npm run typecheck`.
