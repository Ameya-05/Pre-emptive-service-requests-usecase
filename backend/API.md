# API reference

All routes are in [app/main.py](app/main.py). The base URL in development is `http://127.0.0.1:8000`. The frontend calls the same paths through the Vite proxy (`/api`, `/ws`).

FastAPI also serves an interactive version of this list at **http://127.0.0.1:8000/docs**.

> There is no authentication. This is a single-presenter demo, and CORS allows only `http://localhost:5173` and `http://127.0.0.1:5173`.

---

## Errors

There are three error shapes. The frontend's `api.ts` handles all three.

| When | Status | Body |
|---|---|---|
| Business error (transfer or ticket) | 400 / 403 / 404 / 409 | `{"code": "MANAGER_APPROVAL_REQUIRED", "message": "Refunds above ₹50,000 need branch manager approval."}` |
| Simple not-found / bad input | 400 / 404 | `{"detail": "transfer not found"}` |
| Request body fails validation | 422 | `{"detail": [ ...Pydantic errors... ]}` |

Business error codes:

| Code | Status | Raised by |
|---|---|---|
| `INVALID_MPIN` | 400 | Transfer with the wrong MPIN |
| `INVALID_AMOUNT` | 400 | Transfer amount ≤ 0 |
| `UNKNOWN_PAYEE` | 404 | Payee ID not found |
| `NOT_FOUND` | 404 | Ticket ID not found |
| `NO_REFUND` | 409 | Initiating or rejecting on a ticket with no refund |
| `MANAGER_APPROVAL_REQUIRED` | 403 | Staff tried to initiate a refund above ₹50,000 |
| `MANAGER_ONLY` | 403 | Staff tried to reject a refund |
| `ALREADY_PROCESSING` | 409 | Rejecting a refund that has already been initiated |
| `REFUND_OPEN` | 409 | Closing a ticket whose refund is still `REQUESTED`/`PROCESSING` |

> A **declined** transfer (over the limit, or not enough balance) is **not** an error. It returns `200` with `"status": "DECLINED"` and a `decline_code`.

---

## Customer app

### `GET /api/snapshot`
The whole current state for the UI. The frontend reloads it after every `refresh` message.

| Key | Contents |
|---|---|
| `bank` | `{name}` |
| `customer` | Priya's profile |
| `account` | Balance, `daily_limit`, `used_today`, `max_limit`, masked number, IFSC |
| `payees` | List of payees |
| `ledger` | Priya's last 40 ledger rows (newest first) |
| `receiver` | Rahul's name, bank, account, balance and last 8 credits |
| `tickets` | All tickets, newest first |
| `transfers` | Priya's last 20 **live** transfers (no seeded history), each with `timeline` and `refund` |
| `incidents` | Last 30 incidents with all pipeline steps |
| `notifications` | Priya's notifications |
| `activity` | Last 25 monitoring feed rows |
| `metrics` | Impact dashboard numbers (see [app/metrics.py](app/metrics.py)) |
| `demo` | `fault_mode`, `fault_modes`, `language`, `llm` status, `mpin_hint`, `refund_manager_threshold` |

### `POST /api/transfers`
Send money.

```json
{ "payee_id": "P-RAHUL", "amount": 5000, "note": "Lunch", "mode": "IMPS",
  "mpin": "1234", "session_id": "a1b2c3d4", "idempotency_key": "unique-per-click" }
```

| Field | Rules |
|---|---|
| `amount` | > 0 and ≤ 1,00,00,000 |
| `note` | ≤ 60 characters |
| `mode` | `IMPS`, `UPI` or `NEFT` |
| `mpin` | 4–6 characters (must equal `1234`) |
| `session_id` | 4–64 characters; one app session (used to link crashes and transfers) |
| `idempotency_key` | 4–64 characters; sending the same key again returns the same transfer |

**Returns** the transfer: `id`, `status`, `amount`, `rrn`, `payee_name`, `payee_bank`, `payee_account`, `decline_code`, `failure_reason`, `timeline[]` (payment tracker) and `refund` (refund tracker or `null`).

### `GET /api/transfers/{transfer_id}`
One transfer, in the same shape as above.

### `POST /api/telemetry/crash`
The phone reports an app crash (used by the crash scenarios).
```json
{ "session_id": "a1b2c3d4", "screen": "PAYMENT_SUBMIT", "draft": { "payee_id": "P-RAHUL", "amount": 5000, "note": "", "mode": "IMPS" } }
```
`draft` is optional. It is the unsent transfer, kept so the AI can offer a one-tap retry.

### `POST /api/account/limit`
Raise the daily limit (self-service).
```json
{ "new_limit": 250000, "mpin": "1234" }
```
Fails with 400 if the MPIN is wrong or `new_limit` is above ₹5,00,000.

### `POST /api/notifications/{notification_id}/read`
Mark a notification as read. Returns `{"ok": true}`.

### `GET /api/certificates/{cert_id}`
An interest certificate created by the quarter-end run.

---

## Bank staff

The `role` comes from the UI's Staff/Manager switch. `by` is the display name written into the ticket timeline.

### `POST /api/tickets/{ticket_id}/refund/initiate`
```json
{ "role": "staff", "by": "Ravi Kumar (Ops staff)" }
```
Moves the refund `REQUESTED → PROCESSING` and notifies the customer. After `REFUND_CREDIT_SECONDS`, the refund becomes `CREDITED` and the ticket `RESOLVED`. Calling it again does nothing (it returns the ticket). Returns the ticket.

### `POST /api/tickets/{ticket_id}/refund/reject`
Manager only.
```json
{ "role": "manager", "by": "Anita Desai (Branch manager)", "reason": "Customer already received cash at branch" }
```
`reason` is 5–140 characters, and spaces alone are not accepted. It is sent to the customer. Returns the ticket.

### `POST /api/tickets/{ticket_id}/close`
```json
{ "role": "staff", "by": "Ravi Kumar (Ops staff)" }
```
Closes a ticket that has no refund to process. Returns the ticket.

---

## Presenter / demo controls

| Route | Body | Does |
|---|---|---|
| `POST /api/demo/fault` | `{"mode": "double_debit"}` | Arms a fault for the next transfer. Modes: `normal`, `double_debit`, `debit_no_credit`, `crash_not_submitted`, `crash_after_success`, `pending` |
| `POST /api/demo/language` | `{"language": "hi"}` | Phone shows Hindi (`hi`) or English (`en`) messages |
| `POST /api/demo/reset` | `{}` | Wipes and reseeds all data, empties the event queue, sends `reset` to every screen |
| `POST /api/demo/quarter-end` | `{}` | Runs the quarter-end certificate outreach. Returns `{"incident_id": ...}` |
| `POST /api/demo/llm-check` | `{}` | Pings Groq. Returns `{"ok": true, "latency_ms": ..., "model": ...}`, or `{"ok": false, ...}` with the reason |
| `GET /api/health` | n/a | `{"ok": true, "llm": {...}, "pacing": true}` |

---

## WebSocket `/ws`

The browser connects once and receives JSON messages. It sends the text `ping` every 20 s to keep the connection alive. The server sends no reply to pings.

| `type` | Payload | The UI should… |
|---|---|---|
| `refresh` | none | Reload `GET /api/snapshot` (something changed) |
| `incident` | `incident`: full incident object | Update that incident in place (live pipeline animation) |
| `notification` | `notification`: the new notification | Show a push banner on the phone (if it's for C001), then refresh |
| `reset` | none | Clear local UI state, then refresh |

**Design note:** most changes are sent as a bare `refresh`, and the UI pulls the full snapshot. This is simple and always consistent. Only incident steps and notifications are pushed with data, because they need to appear instantly.
