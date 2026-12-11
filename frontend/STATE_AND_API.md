# State and API

How data gets from the backend into the screens, and the four files that handle it: [useLive.ts](src/useLive.ts), [api.ts](src/api.ts), [types.ts](src/types.ts) and [format.ts](src/format.ts).

---

## The model in one picture

```
             ┌───────────── GET /api/snapshot ─────────────┐
             │                                             ▼
 Backend ────┤                                   useLive() → snap ──▶ App ──▶ every component (props)
             │                                             ▲
             └──── WebSocket /ws ──── refresh / reset / incident / notification

 Component ── api.initiateRefund(...) ──▶ Backend changes state ──▶ sends "refresh" ──▶ snap reloads
```

There is **one** piece of shared state, the **snapshot** (`snap`). It is a full copy of everything the UI needs. There is no Redux or Context: `App` gets `snap` from `useLive()` and passes it down as a prop.

Components **never edit** `snap`. To change something, they call the backend through `api.*` and wait for the backend to say `refresh`.

---

## useLive.ts

Returns:

```ts
{ snap, connected, refresh, incoming, clearIncoming, resetTick }
```

| Value | Meaning |
|---|---|
| `snap` | Latest `Snapshot`, or `null` until the first load |
| `connected` | `true` while the WebSocket is open (green **Live** dot) |
| `refresh()` | Reload the snapshot now |
| `incoming` | The newest push notification for Priya (C001). The phone shows it as a banner, then calls `clearIncoming()` |
| `resetTick` | A counter that goes up on every **Reset demo**; the phone watches it to clear its own state |

How it works:
- **First load:** fetches the snapshot straight away.
- **WebSocket** `ws(s)://<same host>/ws`. Vite proxies it to the backend.
  - `refresh` → reloads the snapshot, **debounced by 120 ms**, so a burst of refreshes means one fetch.
  - `incident` → replaces that one incident inside `snap` immediately, so the console animates without waiting for a fetch.
  - `notification` → sets `incoming` (if it's for C001), then refreshes.
  - `reset` → clears `incoming`, increments `resetTick`, then refreshes.
- **Keep-alive:** sends `"ping"` every 20 s.
- **If the socket drops:** reconnects after 1.5 s and **polls the snapshot every 3 s** until it is back. The UI never freezes, even when the backend restarts.

## api.ts

Every backend call goes through `api`. All paths are relative (`/api/...`), so the Vite proxy handles the host.

| Method | HTTP call |
|---|---|
| `api.snapshot()` | `GET /api/snapshot` |
| `api.transfer(draft, mpin, sessionId)` | `POST /api/transfers` (adds a new `idempotency_key` each call) |
| `api.crash(sessionId, screen, draft?)` | `POST /api/telemetry/crash` |
| `api.raiseLimit(newLimit, mpin)` | `POST /api/account/limit` |
| `api.markRead(id)` | `POST /api/notifications/{id}/read` |
| `api.certificate(id)` | `GET /api/certificates/{id}` |
| `api.initiateRefund(id, role, by)` | `POST /api/tickets/{id}/refund/initiate` |
| `api.rejectRefund(id, role, by, reason)` | `POST /api/tickets/{id}/refund/reject` |
| `api.closeTicket(id, role, by)` | `POST /api/tickets/{id}/close` |
| `api.setFault(mode)` | `POST /api/demo/fault` |
| `api.setLanguage("en" \| "hi")` | `POST /api/demo/language` |
| `api.reset()` | `POST /api/demo/reset` |
| `api.quarterEnd()` | `POST /api/demo/quarter-end` |
| `api.llmCheck()` | `POST /api/demo/llm-check` |

Full request and response details: [../backend/API.md](../backend/API.md).

**Errors:** any non-2xx response throws `ApiError(message, status)`. The message is taken from the backend's `message` (business errors) or `detail` (other errors). Components catch it and show the text, e.g.:

```ts
try { await api.initiateRefund(t.id, role, STAFF_NAME[role]); }
catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong"); }
```

**Older backend guard:** `api.snapshot()` fills in safe defaults (`transfers: []`, `refund_manager_threshold: 50000`) and sets `backend_outdated: true` if the backend is too old to send `transfers`. App then shows the amber banner instead of crashing to a blank page.

**`uid()`:** short random ID used for `session_id` and `idempotency_key`.

## types.ts

TypeScript types that **mirror the backend's JSON exactly**. The main ones:

| Type | Backend source |
|---|---|
| `Snapshot` | `snapshot()` in `main.py` |
| `Transfer` + `TrackStep` | `public_transfer()` in `transfer_engine.py` |
| `Refund` | `new_refund()` in `agents/escalation.py` |
| `Ticket` + `TicketTransaction` | `raise_ticket()` / `transaction_details()` in `agents/escalation.py` |
| `Incident`, `Step`, `StepName`, `Verdict`, `ToolCall` | `orchestrator.py`, `agents/reasoning.py` |
| `Notification`, `NotificationAction` | `deliver()` in `agents/notification.py`, plans in `agents/action.py` |
| `Metrics` | `metrics.compute()` |
| `LlmStatus` | `llm.status()` |
| `Draft`, `Payee`, `LedgerEntry`, `Certificate`, `StaffRole` | `store.py` / `anticipation.py` |

**Rule:** when you add or rename a field in the backend, update `types.ts` in the same change, then run `npm run typecheck`. The type checker can only catch mismatches if these types are right.

## format.ts

| Function | Example |
|---|---|
| `inr(250000)` | `₹2,50,000` (Indian grouping) |
| `inr(99.5, { decimals: true })` | `₹99.50` |
| `time(ts)` | Time with seconds, in the `en-IN` locale |
| `dateShort(ts)` | `07 Dec` |
| `ago(ts)` | `12s ago`, `4m ago`, then the date |
| `titleCase("DUPLICATE_DEBIT")` | `Duplicate Debit` |

Use these instead of formatting numbers or dates by hand, so every screen looks the same.
