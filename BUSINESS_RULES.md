# Business rules

These are deliberate decisions, not accidents in the code. Read this before changing anything to do with money, tickets or customer messages. If a rule looks wrong, raise it with the project owner. Don't "fix" it in the code.

Each rule says **what** it is, **where** the code enforces it, and **why** it exists.

---

## 1. AI agents never move money

**What:** No agent ever debits, credits or refunds. When money went wrong, the agents verify the facts, raise a ticket and tell the customer. A bank employee clicks a button to start the refund.

**Where:**
- [backend/app/agents/action.py](backend/app/agents/action.py): `RAISE_REFUND_TICKET` only builds a ticket plan. It never calls the refund API.
- [backend/app/transfer_engine.py](backend/app/transfer_engine.py): `reverse_extra_debit()` is the only function that posts a refund. It is called only from `Orchestrator._credit_refund()`, and that runs only after a staff or manager action.

**Why:** A bank will not let software move money on its own judgement. Keeping a human in the loop is what makes the demo believable to bank customers. Do not reintroduce automatic refunds.

## 2. Tickets are raised only for failures

**What:** A ticket is opened only when money moved wrongly (duplicate debit, debited but not credited, paid twice to the receiver) or when the AI is unsure and a human must look. These never create tickets: crashes where no money moved, limit declines, legitimate repeat payments and pending transfers.

**Where:** `needs_ticket()` in [backend/app/agents/escalation.py](backend/app/agents/escalation.py).

**Why:** Tickets cost staff time. The point of the system is fewer tickets, not more.

## 3. Who can approve a refund

| Refund amount | Who can act | What they can do |
|---|---|---|
| **Up to ₹50,000** | Any bank staff member | **Initiate refund** |
| **Above ₹50,000** | Branch manager only | **Approve & initiate refund**, or **Reject** with a reason |

- The manager's view shows only refunds above ₹50,000. Staff see every ticket, but tickets above ₹50,000 are read-only for them.
- Only the manager can reject. A reason (5–140 characters) is required and is sent to the customer.
- A refund cannot be rejected once it has been initiated.

**Where:**
- The threshold is `REFUND_MANAGER_THRESHOLD = 50000` in [backend/app/config.py](backend/app/config.py).
- `new_refund()` in [backend/app/agents/escalation.py](backend/app/agents/escalation.py) sets `approval_level`.
- `initiate_refund()` and `reject_refund()` in [backend/app/orchestrator.py](backend/app/orchestrator.py) enforce the rules. They return 403 or 409 errors.
- `visibleTickets()` in [frontend/src/components/SidePanels.tsx](frontend/src/components/SidePanels.tsx) filters the manager's view.

**Why:** Large refunds need a senior sign-off, and small ones should not wait for one.

> **Demo only:** the Staff/Manager switch has no login. The backend trusts the `role` the browser sends. A real system must check the role with proper authentication.

## 4. A refund can never happen twice

**What:** Double clicks, two open screens or a retry must never refund twice.

**Where:**
- `initiate_refund()` acts only while the refund status is `REQUESTED`.
- `reverse_extra_debit()` keeps one record per transfer (`REV-<transfer id>`) and returns the existing one if it is called again.

**Why:** Paying a refund twice is as serious as debiting twice.

## 5. Refund lifecycle

```
REQUESTED ──(staff/manager initiates)──▶ PROCESSING ──(core banking, ~4 s in the demo)──▶ CREDITED   (ticket RESOLVED)
    │
    └──(manager rejects with reason)──▶ REJECTED   (ticket REJECTED)
```

The customer's app and the bank screens show the same step-by-step tracker. The customer is notified at every stage: ticket raised, refund started, refund credited (or rejected, with the reason).

## 6. What the customer is promised

**What:** Every refund message must say the money will be back **within 3-5 working days** and include the ticket reference (`Ref TKT-…`). A message must never say the money is already refunded at the moment the ticket is raised.

**Where:** `_valid()` in [backend/app/agents/notification.py](backend/app/agents/notification.py) rejects any AI draft that breaks this rule and uses the approved template instead. `expected_by` on the refund is set to 5 working days ahead (weekends skipped, bank holidays not modelled).

**Why:** It is a clear, safe promise that the bank can keep. See the open issue in §11 about RBI timelines.

## 7. The AI must be confident, and the facts must agree

**What:** Before a refund ticket is raised, three rule checks must all pass:
1. AI confidence is **≥ 0.75** (`CONFIDENCE_THRESHOLD` in `.env`).
2. The ledger confirms the extra or uncredited debit.
3. The transfer has not already been refunded.

If any check fails, the case goes to a specialist as a review ticket (P2) and the customer gets a "we're checking" message.

**Where:** `execute_action()` in [backend/app/agents/action.py](backend/app/agents/action.py).

**Why:** The AI recommends and the rules decide. A wrong or overconfident AI cannot raise a refund on its own.

## 8. Check before offering a retry

**What:** After app crashes, the agent first checks whether the transfer actually went through:
- **Succeeded:** tell the customer it worked and that they should not send again.
- **Pending:** tell them to wait and not retry.
- **Nothing sent:** offer a one-tap retry. The customer still enters their MPIN.

**Where:** The `RETRY_PROMPT` and `CONFIRM_SUCCESS` branches in [backend/app/agents/action.py](backend/app/agents/action.py).

**Why:** A careless "please retry" after a successful transfer causes a real double payment.

## 9. Customer message guardrails

An AI-written message is rejected and replaced by an approved template if it:
- contains a link or URL;
- asks for an OTP, PIN, MPIN, password or CVV;
- is missing the amount, or the ticket reference when there is one;
- is too long (English over 280 characters, Hindi over 320);
- is missing the Hindi version, or the Hindi isn't in Devanagari script;
- is a refund message without "3-5 working days".

The AI is never shown the internal transfer ID or RRN when it writes a message.

**Where:** `_valid()` and `compose()` in [backend/app/agents/notification.py](backend/app/agents/notification.py).

**Why:** Fraudsters send messages with links and PIN requests. A bank message must never look like one.

## 10. Other safety rules

| Rule | Where |
|---|---|
| Every transfer needs the MPIN (demo MPIN is `1234`) | `create_transfer()` in [transfer_engine.py](backend/app/transfer_engine.py) |
| The same request (same `idempotency_key`) never creates a second transfer | `create_transfer()` |
| Self-service daily limit can be raised up to ₹5,00,000 only, with the MPIN | `raise_limit()` in [main.py](backend/app/main.py), `OFFER_LIMIT_INCREASE` checks in [action.py](backend/app/agents/action.py) |
| If Groq fails or hits its rate limit, rules take over and the console says so | [reasoning.py](backend/app/agents/reasoning.py), [llm.py](backend/app/llm.py) |
| A "look-alike duplicate" (separate sessions, separate MPIN, different notes) is **not** flagged to the customer | `LEGITIMATE_REPEAT` in [reasoning.py](backend/app/agents/reasoning.py) |

## 11. Known open issues

These are known and have not been decided yet. Don't change them in code without agreement.

- **RBI timelines:** For failed UPI/IMPS person-to-person transfers, RBI expects the money to be reversed by **T+1** (T is the day of the transaction), with ₹100 per day compensation after that. The demo promises "3-5 working days", which is longer. The business proposal flags this conflict.
- **SMS rules (TRAI DLT):** In India, bank SMS must match pre-registered templates. AI-written SMS text would have to fit those templates in production.
- **No login:** The Staff/Manager role is a demo switch (see §3).
- **No database:** All data is in memory and is lost on restart or **Reset demo**.
