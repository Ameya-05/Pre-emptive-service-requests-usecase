# Testing

The backend has two kinds of checks:

| | Offline tests (`pytest`) | Live check (`check_scenarios.py`) |
|---|---|---|
| Uses Groq? | **No** (rules, or a fake Groq client) | **Yes**, the real model from `backend/.env` |
| Time | A few seconds | About 5 minutes (waits 30 s between scenarios) |
| When to run | After **every** code change | After changing prompts, tools, verdicts or messages, and **before every pitch** |
| Command (from `backend/`) | `.venv\Scripts\python -m pytest -q` | `.venv\Scripts\python scripts\check_scenarios.py` |

The frontend has no tests. Run `npm run typecheck` there (see [../frontend/README.md](../frontend/README.md)).

---

## Offline tests

[tests/conftest.py](tests/conftest.py) sets these **before** the app is imported, so tests are fast and always give the same result:

| Variable | Value | Why |
|---|---|---|
| `LLM_DISABLED` | `1` | Never call Groq; use rule-based reasoning and templates |
| `DEMO_PACING` | `0` | No pauses between steps |
| `PENDING_RESOLVE_SECONDS` | `0.3` | Pending transfers finish quickly |
| `REFUND_CREDIT_SECONDS` | `0` | Refunds are credited immediately |

### What is covered (20 tests)

**[tests/test_scenarios.py](tests/test_scenarios.py)**: every demo scenario through the real API, event bus and agent pipeline.

| Test | Checks |
|---|---|
| `test_1_normal_transfer_stays_silent` | No incident, no message, no ticket; balances correct |
| `test_2_double_debit_ticket_then_staff_refund` | Duplicate detected → P1 ticket → staff refund → credited, notified |
| `test_3_debited_not_credited_ticket_then_staff_refund` | Same flow for a timed-out receiver bank |
| `test_3b_refund_above_50k_needs_manager` | Staff get 403; manager can approve |
| `test_3c_manager_rejects_refund_with_reason` | Reject flow; the reason reaches the customer |
| `test_3d_cannot_reject_after_initiation` | 409 once the refund is processing |
| `test_4a_crash_not_submitted_offers_retry` | Two crashes, nothing sent → retry offer |
| `test_4b_crash_after_success_confirms_no_retry` | Two crashes, it went through → "don't resend" |
| `test_5_limit_decline_offer_then_success` | Limit decline → offer → raise limit → transfer succeeds |
| `test_6_intentional_repeat_is_not_flagged` | ₹500 "Lunch" + ₹500 "Movie" → no customer message |
| `test_7_pending_reassure_then_follow_up` | "Don't retry" → automatic "completed" |
| `test_8_quarter_end_certificates` | Certificates generated and sent |
| `test_wrong_mpin_and_idempotency` | Wrong MPIN rejected; the same key never pays twice |
| `test_hindi_templates_exist` | Every message kind has an EN + HI template |

**[tests/test_llm_path.py](tests/test_llm_path.py)**: the Groq code path, with a **fake client** (no network).

| Test | Checks |
|---|---|
| `test_groq_tool_loop_produces_verdict` | Tool loop works and tool results are fed back to the model |
| `test_invalid_model_output_falls_back_to_rules` | Nonsense from the model → rules |
| `test_tool_glitch_falls_back_to_evidence_mode_with_ai` | Tool-format error → evidence mode, still AI |
| `test_notification_guardrail_rejects_links_and_credential_requests` | Links and PIN requests are blocked |
| `test_notification_accepts_good_ai_draft` | A good draft is used as written |
| `test_notification_rejects_ai_draft_claiming_instant_refund` | A refund message without "3-5 working days" is blocked |

### Writing a new scenario test

Use the helpers at the top of `test_scenarios.py`:

```python
def test_9_my_new_case(client):            # `client` fixture: TestClient + fresh reset
    fault(client, "debit_no_credit")       # arm a fault
    r = send(client, 5000)                 # POST /api/transfers (MPIN 1234, random session/key)
    idle(client)                           # wait until the agent pipeline has finished
    s = snap(client)                       # GET /api/snapshot
    inc = only_incident(s)                 # asserts exactly one incident
    assert inc["verdict"]["verdict"] == "DEBITED_NOT_CREDITED"
    initiate(client, s["tickets"][0]["id"])            # staff initiates the refund
```

Always call `idle(client)` before you assert. The pipeline runs in the background, so without it your test may check too early.

### Testing the Groq path without the network

`test_llm_path.py` replaces `llm.client` with a `FakeCompletions` object that returns scripted replies (tool calls, text, or exceptions). Always put `llm.client = None` back in a `finally:` block so other tests stay offline.

---

## Live check against Groq

[scripts/check_scenarios.py](scripts/check_scenarios.py) runs scenarios 1–7 and the quarter-end run through the real app and the **real model**. For each one it compares the verdict and the customer message kind with `EXPECTED`.

Before you start:
- `backend/.env` must contain a valid `GROQ_API_KEY`.
- The script first prints the AI engine and a Groq connectivity check. If it says `fallback`, the key isn't being picked up.

Shape of the output for one scenario (values in `< >` vary per run):

```
PASS  3 Debited, not credited       <seconds>s
      reasoning: <engine>/<mode> · DEBITED_NOT_CREDITED · <confidence>% · <tokens> tokens · tools: <tools called>
      why: <the model's reasoning>
      message (<engine>): <English message>
      हिंदी: <Hindi message>
```

**Read the `reasoning:` line, not just PASS/FAIL.** A scenario can pass using `rules/-` because Groq failed or hit its rate limit. In that case a `fallback reason:` line is printed. For a pitch you want `groq/agentic` (or `groq/evidence`) on every scenario.

| Variable | Default | Meaning |
|---|---|---|
| `SCENARIO_GAP_SECONDS` | `30` | Pause between scenarios, to stay under Groq's tokens-per-minute limit |
| `DEMO_PACING` | `0` | No animation pauses |
| `PENDING_RESOLVE_SECONDS` | `20` | Longer, so the "pending" message is sent before the transfer completes |

The exit code is `0` if everything passed and `1` if anything failed.

When you add a scenario, add a row to `EXPECTED` and a matching entry in `runs` inside `main()`.
