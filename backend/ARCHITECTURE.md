# Backend architecture

How the backend works, from the moment Priya presses **Pay** to the moment her refund is credited.

---

## 1. The big picture

```
 Browser (React)                                   Backend (one Python process, asyncio)
 ───────────────                                   ─────────────────────────────────────────────────────────────
 Phone app ── POST /api/transfers ───────────────▶ transfer_engine.create_transfer()
           ── POST /api/telemetry/crash ─────────▶ transfer_engine.record_crash()
                                                        │  writes to Store (in-memory bank)
                                                        │  publishes an event
                                                        ▼
                                                   EventBus (asyncio.Queue)
                                                        │
                                                        ▼
                                                   Orchestrator.run()  ── one loop, reads events forever
                                                        │  detect() → candidates
                                                        │  one background task per candidate:
                                                        ▼
                                          ┌─ ① Detection     rules, instant
                                          │  ② Reasoning     Groq + tools → evidence mode → rules
                         run_incident() ──┤  ③ Action        rule checks, decides what to do
                                          │  ④ Escalation    ticket (only for failures)
                                          └─ ⑤ Notification  EN + HI message, guard-railed
                                                        │
 Every screen ◀──── WebSocket /ws ───────────── Hub.broadcast()  (incident steps, notifications, "refresh")
 Ticket card  ── POST /api/tickets/{id}/refund/… ─▶ Orchestrator.initiate_refund() / reject_refund()
```

**Key idea:** the transfer engine and the agents never call each other directly. The engine only **publishes events**. The orchestrator **consumes** them. This mirrors how a real bank would stream core-banking events to a monitoring system.

## 2. Files and their jobs

| File | Job |
|---|---|
| [app/main.py](app/main.py) | Creates the single `store`, `bus`, `hub` and `orchestrator`. Defines every route and the request models (Pydantic). Starts the orchestrator loop on startup (`lifespan`). |
| [app/store.py](app/store.py) | The in-memory "bank": `customers`, `accounts`, `payees`, `transfers`, `ledger`, `tickets`, `incidents`, `notifications`, `crashes`, `certificates`… `reset()` wipes and reseeds everything. Also defines `FAULT_MODES`. |
| [app/transfer_engine.py](app/transfer_engine.py) | Mock payment system: validates, debits, applies the armed fault, credits the receiver, publishes events. Also `reverse_extra_debit()`, the mock refund API. |
| [app/events.py](app/events.py) | `EventBus`: queue of backend events. `Hub`: list of connected browsers; `broadcast()` sends JSON to all of them. |
| [app/orchestrator.py](app/orchestrator.py) | The brain: event loop, the 5-step incident pipeline, pending follow-ups, staff/manager refund actions, quarter-end run. |
| [app/agents/](app/agents/) | One file per agent. See [AGENTS.md](AGENTS.md). |
| [app/llm.py](app/llm.py) | Groq client. `run_tools()` runs the tool-calling loop; `json_completion()` makes a single JSON call. Every failure becomes `LLMError` (or `LLMRateLimited`) so callers can fall back. |
| [app/metrics.py](app/metrics.py) | Works out the Impact dashboard numbers from the store. |
| [app/config.py](app/config.py) | Settings from `.env` and fixed constants. |
| [app/utils.py](app/utils.py) | `now()`, `iso()`, `inr()` (₹ with Indian grouping), `add_working_days()`, `step()` (one tracker row), `new_rrn()`. |

## 3. One transfer, step by step

Example: the presenter arms **Debited, not credited**, and Priya sends ₹5,000 to Rahul.

1. **Phone → API.** `POST /api/transfers` with payee, amount, MPIN, `session_id` and `idempotency_key`.
2. **Transfer engine** (`create_transfer`):
   - wrong MPIN → error `INVALID_MPIN`; unknown payee → `UNKNOWN_PAYEE`;
   - an `idempotency_key` seen before → returns the existing transfer (no second payment);
   - reads the armed fault. One-shot faults switch back to `normal` immediately;
   - creates `TXN-1001`, status `INITIATED`;
   - over the daily limit or the balance → status `DECLINED`, publishes `TRANSFER_DECLINED`, stops;
   - waits 1.2 s (only when `DEMO_PACING` is on) so the spinner is visible;
   - posts the **debit** to the ledger → status `DEBITED`;
   - fault `debit_no_credit` → status `FAILED`, publishes `TRANSFER_FAILED`;
   - calls `hub.refresh()` so every screen reloads, then returns the transfer to the phone.
3. **Orchestrator loop** takes the event off the queue → `detect()` returns a candidate, `DEBITED_NOT_CREDITED_SUSPECTED`. An activity row is added, and `run_incident()` starts as a background task.
4. **Pipeline** (`run_incident`). Each step is marked `running` then `done`/`skipped`/`warning`/`failed`, and each change is broadcast as `{"type": "incident", ...}` so the console animates live:
   - ① Detection: shows the rule that fired.
   - ② Reasoning: Groq investigates with tools → verdict `DEBITED_NOT_CREDITED`, action `RAISE_REFUND_TICKET`.
   - ③ Action: three rule checks pass → plan to notify `FAILED_TXN_REFUND_RAISED`.
   - ④ Escalation: ticket `TKT-1001` (P1, OPEN) with the full transaction record and a refund tracker at `REQUESTED`.
   - ⑤ Notification: AI writes the EN + HI message → guardrails → saved and broadcast as `{"type": "notification"}` → push banner on the phone.
5. **Staff click "Initiate refund"** → `POST /api/tickets/TKT-1001/refund/initiate` → `initiate_refund()`:
   - checks the role against the approval level;
   - refund → `PROCESSING`; customer gets "Refund started" (template);
   - starts `_credit_refund()` in the background.
6. **After `REFUND_CREDIT_SECONDS`** → `reverse_extra_debit()` posts the credit → refund `CREDITED`, ticket `RESOLVED`, transfer `REVERSED` → customer gets "Refund credited" → the incident gets a follow-up line.

## 4. Transfer states

```
INITIATED ──▶ DECLINED                        (limit or balance; no money moved)
    │
    ▼
 DEBITED ──▶ SUCCESS                          (normal, double_debit*)
    │──────▶ FAILED ──▶ REVERSED              (debit_no_credit; REVERSED after refund)
    └──────▶ PENDING ──▶ SUCCESS              (pending; resolves after PENDING_RESOLVE_SECONDS)
```
\* With `double_debit`, the transfer still ends `SUCCESS` (Rahul is credited once), but Priya's ledger has **two debits with the same RRN**.

Every state change also appends a row to `transfer["timeline"]`. That is the customer's **payment tracker**.

## 5. Fault modes

Set by `POST /api/demo/fault` (Presenter panel). Defined in `FAULT_MODES` in [app/store.py](app/store.py).

| Mode | What happens | Resets to `normal` |
|---|---|---|
| `normal` | Transfer succeeds | n/a |
| `double_debit` | Debited twice with the same RRN, receiver credited once | After the next transfer |
| `debit_no_credit` | Debited, receiver's bank "times out", status `FAILED` | After the next transfer |
| `pending` | Status `PENDING`, completes after `PENDING_RESOLVE_SECONDS` | After the next transfer |
| `crash_not_submitted` | **The phone** fakes a crash before sending; it reports crashes via `/api/telemetry/crash` | After the 2nd crash in the session |
| `crash_after_success` | Transfer goes through normally, then **the phone** fakes crashes | After the 2nd crash in the session |

The crash modes are mostly frontend behaviour (see `submitTransfer` and `reopenApp` in [PhoneApp.tsx](../frontend/src/components/PhoneApp.tsx)). The backend only receives crash reports.

## 6. Events on the bus

| Event | Published by | What the orchestrator does |
|---|---|---|
| `TRANSFER_COMPLETED` | Successful transfer | Detection checks for a duplicate RRN, or a look-alike duplicate |
| `TRANSFER_FAILED` | `debit_no_credit` | Detection checks for debited-not-credited |
| `TRANSFER_DECLINED` | Limit or balance decline | Candidate `TRANSACTION_DECLINED` |
| `TRANSFER_PENDING` | `pending` | Candidate `TRANSFER_PENDING` |
| `TRANSFER_RESOLVED` | A pending transfer completes | No detection; runs `pending_follow_up()` → "Transfer completed" message |
| `APP_CRASH` | `/api/telemetry/crash` | Candidate `REPEATED_APP_CRASH` once there are ≥ 2 crashes on transfer screens within 15 min |

Events with no matching rule are logged in the activity feed as "Monitored – no issue".

## 7. Incidents

An incident is one pipeline run. It is stored in `store.incidents` and shown in the AI Agent Console.

- `steps`: one entry each for `detection`, `reasoning`, `action`, `escalation`, `notification`, each with `status`, `summary`, `details` and `ms`.
- `verdict`: the Reasoning Agent's output, including which `engine` produced it (`groq` or `rules`).
- `status` at the end:

| Status | Meaning |
|---|---|
| `running` | Pipeline still going |
| `resolved` | Handled; customer informed (or a refund was credited later) |
| `refund_pending` | Refund ticket raised; waiting for bank staff |
| `watching` | Pending transfer; follow-up will come automatically |
| `escalated` | Sent to a specialist (AI unsure, or a check failed) |
| `no_action` | Legitimate activity; customer not disturbed (a "false alarm prevented") |
| `error` | Unexpected exception; the step that was running is marked `failed` |

`follow_ups` collects later events: pending completed, refund credited, refund rejected, ticket closed.

## 8. Tickets and refunds

Created in [app/agents/escalation.py](app/agents/escalation.py), acted on in [app/orchestrator.py](app/orchestrator.py).

- **Refund ticket (P1).** A verified money failure. SLA is "Refund within 3–5 working days". The ticket text is a template, to save tokens.
- **Review ticket (P2, or P1 if money is involved).** The AI was unsure or a check failed. The ticket text is written by the AI when Groq is available.
- Every ticket carries `transaction` (`transaction_details()`): Txn ID, RRN, mode, both accounts and IFSCs, every debit, every receiver credit, refunds, the amount still owed, and a `timeline` of who did what.
- `refund.approval_level` is `manager` if the amount is over ₹50,000, otherwise `staff`.

Refund status flow and approval rules are in [../BUSINESS_RULES.md](../BUSINESS_RULES.md) §3–§5.

Staff endpoints: `refund/initiate`, `refund/reject` (manager only), `close` (only for tickets with no open refund).

## 9. Concurrency and reset

- **Single process, single event loop.** The orchestrator loop reads one event at a time, but each incident runs as its own `asyncio` task, so incidents can overlap.
- **One bad event never stops monitoring.** `handle()` errors are logged and the loop continues.
- **Reset safety.** `store.generation` goes up on every reset. Long-running tasks (`run_incident`, `_resolve_pending_later`, `_credit_refund`) save the generation at the start and stop if it has changed. Without this, an old incident could write into fresh demo data.
- **Staff acting too early.** `initiate_refund()` and `reject_refund()` wait for the incident pipeline to finish notifying the customer first (`_await_pipeline`).
- `orchestrator.idle()` waits until the queue is empty and no tasks are running. Tests use it.

## 10. Seed data

`_seed()` in [app/store.py](app/store.py) builds the same data on every start and reset. It uses a fixed random seed (42), and dates are relative to "now".

- **Priya Sharma (C001)**, account `A-PRIYA`, IFSC `NOVA0000812`, balance **₹2,85,000**, daily limit **₹1,00,000**.
- **Payees:** Rahul Sharma (Bharat Bank, `P-RAHUL`, starts with ₹12,000), Sunita Sharma / Mom (NovaBank, `P-MOM`), R.K. Properties / Landlord (Metro Bank, `P-LANDLORD`).
- **Six months of history:** salary, rent standing instruction, SIP AutoPay, monthly transfer to Mom, merchant UPI spends, and frequent small transfers to Rahul, often **two in one day**. That last pattern is what lets the AI judge scenario 6 as legitimate.
- **Mandates:** SIP ₹5,000 (5th of the month), rent ₹18,000 (1st of the month).
- **Deposits** for 5 customers (C001, C003–C006), used by the quarter-end certificate run. C005 is a senior citizen.

Live transfers get IDs from `TXN-1001`. Seeded ones use `TXN-0100` and up and have `seeded: True`.

## 11. Moving to production (talking points)

| Demo piece | Production equivalent |
|---|---|
| `store.py` (memory) | The bank's databases |
| `transfer_engine.py` | Adapters for CBS, the payment switch / NPCI, app crash telemetry (e.g. Crashlytics) |
| `EventBus` (asyncio queue) | Kafka or Redis Streams |
| Ticket dicts | ServiceNow / Salesforce / Freshdesk |
| Staff/Manager switch | Real login and role checks |
| Groq cloud | `gpt-oss-120b` is open-weight, so it can run on-premises or in the bank's private cloud |
| Push/SMS (simulated) | Real channels, with consent, DND and TRAI DLT templates |

The agents themselves stay the same; only the adapters change.
