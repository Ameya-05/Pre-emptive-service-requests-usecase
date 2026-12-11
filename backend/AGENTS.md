# Agents

The backend has six agents. Five of them form a pipeline that runs for every detected issue. The sixth (Anticipation) runs on demand. All agent code is in [app/agents/](app/agents/).

```
event ─▶ ① Detection ─▶ ② Reasoning ─▶ ③ Action ─▶ ④ Escalation ─▶ ⑤ Notification ─▶ customer
          rules only     AI + tools     rules        ticket          AI + guardrails
                         (or rules)                  (failures only) (or template)
```

**The golden rule:** the AI **recommends** and the rules **decide**. The AI never moves money and never sends a message that hasn't passed the guardrails. See [../BUSINESS_RULES.md](../BUSINESS_RULES.md).

| # | Agent | File | Uses AI? |
|---|---|---|---|
| ① | Detection | [detection.py](app/agents/detection.py) | No |
| ② | Reasoning | [reasoning.py](app/agents/reasoning.py) + [tools.py](app/agents/tools.py) | Yes, with fallbacks |
| ③ | Action | [action.py](app/agents/action.py) | No |
| ④ | Escalation (Ticket) | [escalation.py](app/agents/escalation.py) | Only for review tickets |
| ⑤ | Notification | [notification.py](app/agents/notification.py) | Yes, with guardrails and templates |
| ⑥ | Anticipation | [anticipation.py](app/agents/anticipation.py) | No (messages may use AI) |

The orchestrator ([app/orchestrator.py](app/orchestrator.py), `run_incident`) calls them in order.

---

## ① Detection Agent

**Input:** one event from the bus. **Output:** a list of *candidates* (usually zero or one).

A candidate is a dict: `type`, `title`, `customer_id`, `transfer_id`, `session_id`, `rule` (human-readable reason) and `facts`.

| Candidate type | Fires when |
|---|---|
| `DUPLICATE_DEBIT_SUSPECTED` | One transfer has more than one debit with the **same RRN** |
| `DEBITED_NOT_CREDITED_SUSPECTED` | Transfer `FAILED`, customer was debited, receiver not credited |
| `POSSIBLE_DUPLICATE_TRANSFER` | A `SUCCESS` transfer has the same payee and the same amount as another live transfer within **10 minutes** |
| `TRANSACTION_DECLINED` | Any `TRANSFER_DECLINED` event |
| `TRANSFER_PENDING` | Any `TRANSFER_PENDING` event |
| `REPEATED_APP_CRASH` | ≥ 2 unclaimed crashes on transfer screens (`PAYMENT_SUBMIT`, `PAYMENT_PROCESSING`, `TRANSFER_STATUS`, `REVIEW`, `MPIN`) within **15 minutes** |

Detection is deliberately **over-sensitive**. `POSSIBLE_DUPLICATE_TRANSFER` also fires for two genuine ₹500 payments; it is the Reasoning Agent's job to dismiss those (scenario 6).

---

## ② Reasoning Agent

**Input:** a candidate. **Output:** a *verdict* dict.

```
verdict, recommended_action, confidence (0–1), reasoning, evidence[], customer_facing_cause,
suggested_daily_limit (limit offers only), engine ("groq" | "rules"), mode ("agentic" | "evidence"),
tool_calls[], latency_ms, fallback_reason
```

### Three layers, so the demo never breaks

| Layer | When | How |
|---|---|---|
| **1. Agentic** | Groq is available | `llm.run_tools()`: the model picks tools, reads the results, then calls `submit_verdict`. At most 8 round trips. |
| **2. Evidence mode** | Layer 1 failed with a normal error (bad tool-call format, invalid verdict…) | The agent runs the standard tools itself (`_evidence_plan`) and the model reasons over the results in **one** JSON call. |
| **3. Rules** | No key, Groq unreachable, **rate limited**, or layers 1–2 failed | `rule_reason()`: hand-written logic that reaches the same safe outcome. The console shows "Rule engine". |

A rate limit (`LLMRateLimited`) skips straight to rules, because a second call right now would fail too.

`_validate()` rejects any verdict or action that isn't in the allowed lists. Confidence is clamped to 0–1, and text is truncated.

### Which tools each candidate may use (`TOOLSETS`)

| Candidate | Tools offered |
|---|---|
| `DUPLICATE_DEBIT_SUSPECTED` | `get_transfer`, `get_ledger_for_transfer`, `get_beneficiary_credit_status` |
| `DEBITED_NOT_CREDITED_SUSPECTED` | same as above |
| `POSSIBLE_DUPLICATE_TRANSFER` | `get_transfer`, `get_customer_payment_pattern`, `get_active_mandates`, `get_beneficiary_credit_status` |
| `REPEATED_APP_CRASH` | `get_session_activity`, `get_transfer` |
| `TRANSACTION_DECLINED` | `get_transfer`, `get_account_limits` |
| `TRANSFER_PENDING` | `get_transfer`, `get_beneficiary_credit_status` |

### Expected verdicts

These are written in `SYSTEM_PROMPT` and mirrored in `rule_reason()`. Keep the two in sync.

| Situation | Verdict | Recommended action |
|---|---|---|
| Same RRN debited twice, receiver credited once | `DUPLICATE_DEBIT` | `RAISE_REFUND_TICKET` |
| Debited, receiver never credited | `DEBITED_NOT_CREDITED` | `RAISE_REFUND_TICKET` |
| Two separate, MPIN-authorised payments; history shows repeats | `LEGITIMATE_REPEAT` | `NO_ACTION` |
| Same session, receiver credited twice | `DUPLICATE_PAYMENT_TO_BENEFICIARY` | `RAISE_RECALL_REQUEST` |
| Crashes, transfer actually succeeded | `TRANSFER_SUCCEEDED` | `CONFIRM_SUCCESS` |
| Crashes, transfer pending | `PENDING_AT_SWITCH` | `REASSURE_PENDING` |
| Crashes, nothing sent | `TRANSFER_NOT_COMPLETED` | `RETRY_PROMPT` |
| Over daily limit | `LIMIT_DECLINE` | `OFFER_LIMIT_INCREASE` (new limit = used today + amount, rounded up to the next ₹50,000, max ₹5,00,000) |
| Not enough balance | `INSUFFICIENT_FUNDS_DECLINE` | `INFORM_CUSTOMER` |
| Pending at switch | `PENDING_AT_SWITCH` | `REASSURE_PENDING` |
| Evidence missing or conflicting | `UNCERTAIN` | `ESCALATE` |

### Tools ([tools.py](app/agents/tools.py))

All tools are **read-only**. The AI path and the rules path use the same functions.

| Tool | Returns |
|---|---|
| `get_transfer` | Status, amount, payee, RRN, session, MPIN flag, decline/failure reason |
| `get_ledger_for_transfer` | Customer debits, `debits_sharing_same_rrn`, reversals, totals |
| `get_beneficiary_credit_status` | How many times the receiver was credited, and the bank response (`CREDITED`/`TIMEOUT`/`AWAITING_CONFIRMATION`/`NOT_SENT`) |
| `get_recent_transfers` | Customer's transfers in the last N minutes |
| `get_session_activity` | Crashes and transfers in one app session, plus any unsent draft |
| `get_active_mandates` | Active SIP / AutoPay / standing instructions |
| `get_customer_payment_pattern` | Six-month habits towards one payee (count, repeat days, common amounts, notes) |
| `get_account_limits` | Balance, daily limit, used today, maximum self-service limit |

To add a tool, write the function, add it to `TOOLS` and `TOOL_SCHEMAS`, and add it to the relevant `TOOLSETS` entry.

---

## ③ Action Agent

**Input:** candidate + verdict. **Output:** an action result: `status` (`done`/`skipped`/`blocked`/`failed`), `summary`, `checks[]`, `notification_plan`, `needs_escalation`, `escalation_reason`, `outcome`.

For each recommended action, the agent runs rule checks using the same tools. If any check fails, the result is **blocked**: the case escalates to a specialist and the customer gets an "under review" message.

| Recommended action | Checks | Customer message (`notification_plan.kind`) |
|---|---|---|
| `NO_ACTION` | none | none: customer not disturbed |
| `ESCALATE` / verdict `UNCERTAIN` | n/a, always escalates | `UNDER_REVIEW` |
| `RAISE_REFUND_TICKET` | confidence ≥ 0.75; ledger confirms; not already refunded | `DUPLICATE_REFUND_RAISED` or `FAILED_TXN_REFUND_RAISED` |
| `RETRY_PROMPT` | no money moved in the session; saved draft exists; confidence ≥ 0.75 | `RETRY_OFFER` + **Retry transfer** button |
| `CONFIRM_SUCCESS` | a transfer in the session is `SUCCESS` | `TRANSFER_CONFIRMED` + **View receipt** |
| `REASSURE_PENDING` | transfer still `PENDING` (if it has completed meanwhile, it sends `PENDING_COMPLETED`) | `PENDING_REASSURE` |
| `OFFER_LIMIT_INCREASE` | decline code is `LIMIT_EXCEEDED`; balance covers it; suggested limit ≤ ₹5,00,000 | `LIMIT_OFFER` + **Raise limit** button |
| `INFORM_CUSTOMER` | decline verified | `INSUFFICIENT_FUNDS` |
| `RAISE_RECALL_REQUEST` | none; always escalates to ops | `RECALL_REFUND_RAISED` |

The buttons are `action` objects attached to the notification (`RETRY_TRANSFER`, `RAISE_LIMIT`, `VIEW_HISTORY`, `TRACK_TRANSFER`, `VIEW_CERTIFICATE`). The phone app knows how to handle each one.

---

## ④ Escalation (Ticket) Agent

**Input:** incident, candidate, verdict, action. **Output:** a ticket (or nothing).

- `needs_ticket()`: a ticket is raised **only** if the action escalated, **or** the verdict is a money failure and the action succeeded.
- **Refund ticket:** priority P1, SLA "Refund within 3–5 working days", template text.
- **Review ticket:** priority P1 if money is involved (SLA 4 hours), otherwise P2 (SLA 24 hours). When Groq is available, the AI writes a short hand-over (`title`, `summary`, `next_steps`) for the specialist.
- `transaction_details()` builds the full transaction record attached to the ticket.
- `new_refund()` creates the refund tracker (`REQUESTED`) with `approval_level` (`manager` if > ₹50,000) and `expected_by` (5 working days).

What happens after the ticket (initiate / reject / credit) is handled by the orchestrator. See [ARCHITECTURE.md](ARCHITECTURE.md) §8.

---

## ⑤ Notification Agent

**Input:** customer, message kind, facts. **Output:** `title_en`, `body_en`, `title_hi`, `body_hi`, `engine`, `guard_note`.

- `compose()` asks Groq for a message, using a per-kind **intent** (`INTENTS`) and strict writing rules (`SYSTEM`).
- `_valid()` checks the draft (links, PIN requests, length, Hindi, amount, ticket reference, "3-5 working days" for refunds). If any check fails, the approved `template()` is used instead and `guard_note` explains why. The console shows this.
- If Groq is unavailable, the template is used directly.
- `deliver()` saves the notification (channels: Push + SMS) with its optional action button.

Message kinds:

| Kind | Sent when | Written by |
|---|---|---|
| `DUPLICATE_REFUND_RAISED`, `FAILED_TXN_REFUND_RAISED`, `RECALL_REFUND_RAISED` | Refund ticket raised | AI, checked |
| `UNDER_REVIEW` | Escalated to a specialist | AI, checked |
| `RETRY_OFFER`, `TRANSFER_CONFIRMED` | After app crashes | AI, checked |
| `PENDING_REASSURE`, `PENDING_COMPLETED` | Pending transfer, and when it completes | AI, checked |
| `LIMIT_OFFER`, `INSUFFICIENT_FUNDS` | Declines | AI, checked |
| `REFUND_INITIATED`, `REFUND_REJECTED` | Staff/manager act | **Template only** (saves tokens) |
| `TICKET_RESOLVED` | Refund credited | AI, checked |
| `CERTIFICATE_READY` | Quarter-end run | AI for Priya only; template for the others |

**Every kind must have a template** in English and Hindi. `test_hindi_templates_exist` checks this.

---

## ⑥ Anticipation Agent

Triggered by **Presenter → Fast-forward** (`POST /api/demo/quarter-end`). It runs through `Orchestrator.run_quarter_end()`, not the normal event pipeline.

- `analyse()`: finds the next quarter end and works out each deposit holder's quarterly interest and TDS (10% if yearly interest is above ₹40,000, or ₹50,000 for senior citizens).
- `generate_certificate()`: creates a certificate (`CERT-0001`, …) that the phone can open.
- Messages: `CERTIFICATE_READY` to all 5 customers. Only Priya's appears on the phone.

---

## Adding a new scenario: checklist

1. **Engine** (if a new failure is needed): add the mode to `FAULT_MODES` (and to `ONE_SHOT_TRANSFER_FAULTS` if it should reset after one transfer) in [store.py](app/store.py), then add its behaviour in `create_transfer()` and publish an event.
2. **Detection:** add a rule in [detection.py](app/agents/detection.py) that returns a new candidate type.
3. **Reasoning:** add the type to `TOOLSETS`, describe the expected outcome in `SYSTEM_PROMPT`, add any new verdict or action to `VERDICTS`/`ACTIONS`, **and** add a branch in `rule_reason()`. The rules fallback is required.
4. **Action:** add a branch in `execute_action()` with rule checks and a `notification_plan`.
5. **Notification:** add an entry to `INTENTS` and an EN + HI entry to `template()`.
6. **Metrics:** add a label to `KIND_LABELS` in [metrics.py](app/metrics.py).
7. **Frontend:** add the scenario to `SCENARIOS` in [PresenterPanel.tsx](../frontend/src/components/PresenterPanel.tsx). If there is a new button type, update `NotificationAction` in [types.ts](../frontend/src/types.ts) and `handleAction()` in [PhoneApp.tsx](../frontend/src/components/PhoneApp.tsx).
8. **Tests:** add a test in [tests/test_scenarios.py](tests/test_scenarios.py) and an `EXPECTED` row in [scripts/check_scenarios.py](scripts/check_scenarios.py). See [TESTING.md](TESTING.md).
