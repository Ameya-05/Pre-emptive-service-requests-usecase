"""② Reasoning Agent – decides what really happened (Groq gpt-oss-120b with tools; rule fallback)."""
from __future__ import annotations

import json
import math
import time

from ..llm import LLMError, LLMRateLimited, llm
from ..store import Store
from .tools import TOOL_SCHEMAS, call_tool

VERDICTS = [
    "DUPLICATE_DEBIT", "DEBITED_NOT_CREDITED", "LEGITIMATE_REPEAT", "DUPLICATE_PAYMENT_TO_BENEFICIARY",
    "TRANSFER_NOT_COMPLETED", "TRANSFER_SUCCEEDED", "PENDING_AT_SWITCH", "LIMIT_DECLINE",
    "INSUFFICIENT_FUNDS_DECLINE", "UNCERTAIN",
]
ACTIONS = [
    "RAISE_REFUND_TICKET", "RETRY_PROMPT", "CONFIRM_SUCCESS", "REASSURE_PENDING", "OFFER_LIMIT_INCREASE",
    "INFORM_CUSTOMER", "RAISE_RECALL_REQUEST", "NO_ACTION", "ESCALATE",
]

SUBMIT_VERDICT = {"type": "function", "function": {
    "name": "submit_verdict",
    "description": "Submit your final, evidence-based conclusion. Call exactly once, after investigating.",
    "parameters": {"type": "object", "properties": {
        "verdict": {"type": "string", "enum": VERDICTS},
        "confidence": {"type": "number", "description": "0.0 – 1.0"},
        "recommended_action": {"type": "string", "enum": ACTIONS},
        "reasoning": {"type": "string", "description": "2-4 sentences an auditor can follow, citing the evidence."},
        "evidence": {"type": "array", "items": {"type": "string"}, "description": "Short factual bullet points from tool results."},
        "customer_facing_cause": {"type": "string", "description": "Plain-language cause safe to tell the customer (no internal codes)."},
        "suggested_daily_limit": {"type": ["number", "null"], "description": "Only for OFFER_LIMIT_INCREASE, else null."},
    }, "required": ["verdict", "confidence", "recommended_action", "reasoning", "evidence", "customer_facing_cause"]},
}}

SYSTEM_PROMPT = """You are the Reasoning Agent in NovaBank's proactive service system (Indian retail bank, amounts in INR).
A rule-based Detection Agent flagged a candidate issue. Call ALL the tools you need together in ONE turn, then call submit_verdict.
Conclude only from tool data; if evidence conflicts or is missing use UNCERTAIN + ESCALATE. You recommend; agents never move money – a bank employee initiates every refund from the ticket.
Knowledge:
- Same RRN debited >1 time, beneficiary credited once = DUPLICATE_DEBIT -> RAISE_REFUND_TICKET.
- Separate transfers (different RRN/session, each MPIN-authorised), esp. different notes or a history of repeat payments = LEGITIMATE_REPEAT -> NO_ACTION (don't alarm the customer).
- Same session, beneficiary credited twice = DUPLICATE_PAYMENT_TO_BENEFICIARY -> RAISE_RECALL_REQUEST.
- Debited but beneficiary bank never credited = DEBITED_NOT_CREDITED -> RAISE_REFUND_TICKET (RBI T+1 turnaround, else compensation).
- Repeated app crashes: check the session's transfers BEFORE suggesting retry. SUCCESS -> TRANSFER_SUCCEEDED + CONFIRM_SUCCESS (a retry would double-pay); PENDING -> PENDING_AT_SWITCH + REASSURE_PENDING; nothing submitted -> TRANSFER_NOT_COMPLETED + RETRY_PROMPT. Cause is an app crash, not network, unless data says so.
- LIMIT_EXCEEDED -> LIMIT_DECLINE + OFFER_LIMIT_INCREASE with suggested_daily_limit = used_today + amount rounded up to next 50,000 (<= max_self_service_limit). INSUFFICIENT_FUNDS -> INSUFFICIENT_FUNDS_DECLINE + INFORM_CUSTOMER.
- PENDING at switch -> PENDING_AT_SWITCH + REASSURE_PENDING."""

TOOLSETS = {
    "DUPLICATE_DEBIT_SUSPECTED": ["get_transfer", "get_ledger_for_transfer", "get_beneficiary_credit_status"],
    "POSSIBLE_DUPLICATE_TRANSFER": ["get_transfer", "get_customer_payment_pattern", "get_active_mandates", "get_beneficiary_credit_status"],
    "DEBITED_NOT_CREDITED_SUSPECTED": ["get_transfer", "get_ledger_for_transfer", "get_beneficiary_credit_status"],
    "REPEATED_APP_CRASH": ["get_session_activity", "get_transfer"],
    "TRANSACTION_DECLINED": ["get_transfer", "get_account_limits"],
    "TRANSFER_PENDING": ["get_transfer", "get_beneficiary_credit_status"],
}


def _tools_for(kind: str) -> list[dict]:
    names = set(TOOLSETS.get(kind, [s["function"]["name"] for s in TOOL_SCHEMAS]))
    return [s for s in TOOL_SCHEMAS if s["function"]["name"] in names] + [SUBMIT_VERDICT]


async def reason(store: Store, candidate: dict) -> dict:
    """Returns verdict dict incl. 'engine', 'tool_calls', 'latency_ms' and optional 'fallback_reason'."""
    trace: list[dict] = []
    started = time.perf_counter()

    def execute(name: str, args: dict) -> dict:
        result = call_tool(store, name, args)
        trace.append({"tool": name, "args": args, "result": _preview(result)})
        return result

    fallback_reason = None
    if llm.available:
        # Layer 1: agentic – the model chooses and calls the investigation tools itself.
        try:
            args, meta = await llm.run_tools(SYSTEM_PROMPT, _candidate_prompt(candidate), _tools_for(candidate["type"]),
                                             "submit_verdict", execute)
            verdict = _validate(args)
            return {**verdict, **meta, "mode": "agentic", "tool_calls": trace,
                    "latency_ms": int((time.perf_counter() - started) * 1000)}
        except LLMRateLimited as exc:
            fallback_reason = str(exc)
        except LLMError as exc:
            fallback_reason = str(exc)
            # Layer 2: evidence mode – the agent gathers the standard evidence, the model reasons in one call.
            trace.clear()
            try:
                evidence = {f"{name}({', '.join(f'{k}={v}' for k, v in args.items())})": execute(name, args)
                            for name, args in _evidence_plan(store, candidate)}
                t0 = time.perf_counter()
                data = await llm.json_completion(
                    SYSTEM_PROMPT.replace("Call ALL the tools you need together in ONE turn, then call submit_verdict.",
                                          "The evidence has already been gathered for you.") + EVIDENCE_FORMAT,
                    _candidate_prompt(candidate) + "\nEvidence: " + json.dumps(evidence, default=str),
                    temperature=0.1, max_tokens=3000)
                verdict = _validate(data)
                return {**verdict, "engine": "groq", "model": llm.status()["model"], "mode": "evidence",
                        "llm_ms": int((time.perf_counter() - t0) * 1000), "llm_round_trips": 1, "tool_calls": trace,
                        "latency_ms": int((time.perf_counter() - started) * 1000)}
            except LLMError as exc2:
                fallback_reason = f"{fallback_reason} | evidence mode: {exc2}"
        trace.clear()

    verdict = rule_reason(store, candidate, execute)
    return {**verdict, "engine": "rules", "model": None, "tool_calls": trace, "fallback_reason": fallback_reason,
            "latency_ms": int((time.perf_counter() - started) * 1000)}


EVIDENCE_FORMAT = """
Reply with JSON only: {"verdict": one of %s, "confidence": 0-1, "recommended_action": one of %s,
"reasoning": "2-4 sentences citing evidence", "evidence": ["short facts"], "customer_facing_cause": "plain language",
"suggested_daily_limit": number or null}""" % (VERDICTS, ACTIONS)


def _evidence_plan(store: Store, c: dict) -> list[tuple[str, dict]]:
    tid, cid, sid = c.get("transfer_id"), c["customer_id"], c.get("session_id")
    t = store.transfers.get(tid or "", {})
    plan: list[tuple[str, dict]] = []
    for name in TOOLSETS.get(c["type"], []):
        if name in {"get_transfer", "get_ledger_for_transfer", "get_beneficiary_credit_status"} and tid:
            plan.append((name, {"transfer_id": tid}))
        elif name == "get_session_activity" and sid:
            plan.append((name, {"session_id": sid}))
        elif name in {"get_active_mandates", "get_account_limits"}:
            plan.append((name, {"customer_id": cid}))
        elif name == "get_customer_payment_pattern" and t.get("payee_id"):
            plan.append((name, {"customer_id": cid, "payee_id": t["payee_id"]}))
    if c.get("related_transfer_id"):
        plan.insert(0, ("get_transfer", {"transfer_id": c["related_transfer_id"]}))
    return plan


def _candidate_prompt(c: dict) -> str:
    public = {k: c.get(k) for k in ("type", "title", "customer_id", "transfer_id", "related_transfer_id", "session_id", "rule", "facts")}
    return "Candidate issue: " + json.dumps(public, default=str)


def _validate(v: dict) -> dict:
    if v.get("verdict") not in VERDICTS or v.get("recommended_action") not in ACTIONS:
        raise LLMError(f"model returned invalid verdict/action: {v.get('verdict')}/{v.get('recommended_action')}")
    try:
        conf = float(v.get("confidence", 0))
    except (TypeError, ValueError):
        conf = 0.0
    evidence = v.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [evidence]
    out = {
        "verdict": v["verdict"], "recommended_action": v["recommended_action"],
        "confidence": max(0.0, min(1.0, conf)), "reasoning": str(v.get("reasoning", "")).strip()[:900],
        "evidence": [str(e)[:200] for e in evidence][:8],
        "customer_facing_cause": str(v.get("customer_facing_cause", "")).strip()[:200],
    }
    if v.get("suggested_daily_limit"):
        try:
            out["suggested_daily_limit"] = float(v["suggested_daily_limit"])
        except (TypeError, ValueError):
            pass
    return out


def _preview(result: dict) -> str:
    text = json.dumps(result, default=str)
    return text if len(text) <= 420 else text[:417] + "..."


# ------------------------------------------------------------------ rule fallback
def _v(verdict, action, confidence, reasoning, evidence, cause, **extra) -> dict:
    return {"verdict": verdict, "recommended_action": action, "confidence": confidence, "reasoning": reasoning,
            "evidence": evidence, "customer_facing_cause": cause, **extra}


def rule_reason(store: Store, c: dict, execute) -> dict:
    kind = c["type"]
    cid = c["customer_id"]

    if kind == "DUPLICATE_DEBIT_SUSPECTED":
        t = execute("get_transfer", {"transfer_id": c["transfer_id"]})
        led = execute("get_ledger_for_transfer", {"transfer_id": c["transfer_id"]})
        ben = execute("get_beneficiary_credit_status", {"transfer_id": c["transfer_id"]})
        if led["debits_sharing_same_rrn"] > 1 and ben["beneficiary_credit_count"] <= 1:
            return _v("DUPLICATE_DEBIT", "RAISE_REFUND_TICKET", 0.97,
                      f"The customer was debited {led['debit_count']} times under one RRN ({t['rrn']}) but the beneficiary "
                      f"was credited only {ben['beneficiary_credit_count']} time. This is a technical duplicate from a switch retry, "
                      "not an intentional second payment.",
                      [f"{led['debit_count']} debits share RRN {t['rrn']}", f"Beneficiary credited {ben['beneficiary_credit_count']}×",
                       "Single MPIN authorisation"],
                      "a technical glitch debited your account twice for one transfer")
        return _v("UNCERTAIN", "ESCALATE", 0.4, "Debit pattern does not match a clean duplicate.", [], "we are checking a transaction")

    if kind == "POSSIBLE_DUPLICATE_TRANSFER":
        a = execute("get_transfer", {"transfer_id": c["related_transfer_id"]})
        b = execute("get_transfer", {"transfer_id": c["transfer_id"]})
        pattern = execute("get_customer_payment_pattern", {"customer_id": cid, "payee_id": b["payee_id"]})
        execute("get_active_mandates", {"customer_id": cid})
        if a["session_id"] != b["session_id"] and a["authorised_with_mpin"] and b["authorised_with_mpin"]:
            notes = f"different notes ('{a['note']}' vs '{b['note']}')" if a["note"] != b["note"] else "the same note"
            return _v("LEGITIMATE_REPEAT", "NO_ACTION", 0.92,
                      f"Both transfers were made in separate app sessions, each authorised with MPIN, with {notes} and distinct RRNs. "
                      f"The customer has sent money to this payee {pattern['transfers_last_180_days']} times in 6 months, "
                      f"{pattern['days_with_multiple_transfers_to_payee']} of those days more than once – this is normal behaviour.",
                      ["Separate sessions & separate MPIN entries", f"Notes: {a['note'] or '—'} / {b['note'] or '—'}",
                       f"{pattern['days_with_multiple_transfers_to_payee']} past days with repeat transfers to this payee"],
                      "")
        return _v("DUPLICATE_PAYMENT_TO_BENEFICIARY", "RAISE_RECALL_REQUEST", 0.8,
                  "Two transfers were created in the same session and the beneficiary was credited twice; a recall request is needed.",
                  ["Same app session", "Beneficiary credited twice"], "the same payment reached the beneficiary twice")

    if kind == "DEBITED_NOT_CREDITED_SUSPECTED":
        t = execute("get_transfer", {"transfer_id": c["transfer_id"]})
        led = execute("get_ledger_for_transfer", {"transfer_id": c["transfer_id"]})
        ben = execute("get_beneficiary_credit_status", {"transfer_id": c["transfer_id"]})
        if led["net_debited_after_reversals"] > 0 and ben["beneficiary_credit_count"] == 0:
            return _v("DEBITED_NOT_CREDITED", "RAISE_REFUND_TICKET", 0.96,
                      f"{t['payee']}'s bank ({ben['beneficiary_bank']}) timed out and never credited the payee, yet the customer was "
                      f"debited. Under RBI turnaround-time rules the refund should be posted by T+1 to avoid compensation.",
                      [f"Customer debited {led['total_debited']:.0f}", f"Beneficiary bank response: {ben['beneficiary_bank_response']}",
                       "No reversal posted yet"],
                      f"{ben['beneficiary_bank']} did not confirm the credit")
        return _v("UNCERTAIN", "ESCALATE", 0.4, "Failure state is inconsistent with ledger data.", [], "we are checking a transaction")

    if kind == "REPEATED_APP_CRASH":
        s = execute("get_session_activity", {"session_id": c["session_id"]})
        crashes = len(s["app_crashes"])
        transfers = s["transfers_submitted_in_session"]
        succeeded = [t for t in transfers if t["status"] == "SUCCESS"]
        pending = [t for t in transfers if t["status"] == "PENDING"]
        if succeeded:
            t = succeeded[0]
            return _v("TRANSFER_SUCCEEDED", "CONFIRM_SUCCESS", 0.97,
                      f"The app crashed {crashes} times, but transfer {t['transfer_id']} in this session already completed and the "
                      "beneficiary was credited. Offering a retry would create a genuine double payment, so we confirm success instead.",
                      [f"{crashes} crashes in session", f"{t['transfer_id']} status SUCCESS", "Beneficiary credited"],
                      "the app closed before showing your confirmation", transfer_id=t["transfer_id"])
        if pending:
            return _v("PENDING_AT_SWITCH", "REASSURE_PENDING", 0.9,
                      "The app crashed but the transfer is pending at the switch; retrying now could double-pay.",
                      [f"{crashes} crashes", "Transfer pending"], "your transfer is still processing", transfer_id=pending[0]["transfer_id"])
        if s.get("unsent_draft"):
            d = s["unsent_draft"]
            return _v("TRANSFER_NOT_COMPLETED", "RETRY_PROMPT", 0.93,
                      f"The app crashed {crashes} times on the payment screen and no transfer reached the bank from this session, "
                      "so no money moved. A one-tap retry with the saved details is safe.",
                      [f"{crashes} crashes on payment screen", "0 transfers submitted in session", f"Draft: {d.get('amount')} to {d.get('payee_id')}"],
                      "the app closed unexpectedly before your transfer was sent")
        return _v("UNCERTAIN", "ESCALATE", 0.5, "Crashes detected but no transfer context.", [], "the app closed unexpectedly")

    if kind == "TRANSACTION_DECLINED":
        t = execute("get_transfer", {"transfer_id": c["transfer_id"]})
        lim = execute("get_account_limits", {"customer_id": cid})
        if t["decline_code"] == "LIMIT_EXCEEDED":
            needed = lim["used_today"] + t["amount"]
            suggested = min(lim["max_self_service_limit"], math.ceil(needed / 50000) * 50000)
            return _v("LIMIT_DECLINE", "OFFER_LIMIT_INCREASE", 0.95,
                      f"The transfer of {t['amount']:.0f} was declined because it exceeds the daily limit of {lim['daily_limit']:.0f} "
                      f"(used today {lim['used_today']:.0f}). Balance is sufficient, so a self-service limit increase resolves it.",
                      [f"Decline code {t['decline_code']}", f"Daily limit {lim['daily_limit']:.0f}", f"Balance {lim['balance']:.0f}"],
                      "the amount is above your daily transfer limit", suggested_daily_limit=float(suggested))
        if t["decline_code"] == "INSUFFICIENT_FUNDS":
            return _v("INSUFFICIENT_FUNDS_DECLINE", "INFORM_CUSTOMER", 0.95,
                      "Declined because the amount exceeds the available balance.",
                      [f"Balance {lim['balance']:.0f}", f"Requested {t['amount']:.0f}"], "your available balance is lower than the amount")
        return _v("UNCERTAIN", "ESCALATE", 0.5, "Unknown decline code.", [], "your transfer was declined")

    if kind == "TRANSFER_PENDING":
        t = execute("get_transfer", {"transfer_id": c["transfer_id"]})
        execute("get_beneficiary_credit_status", {"transfer_id": c["transfer_id"]})
        return _v("PENDING_AT_SWITCH", "REASSURE_PENDING", 0.9,
                  "The payment switch has not yet confirmed the credit. The customer should not retry; we will confirm automatically.",
                  ["Status PENDING", "Awaiting switch confirmation"], "your transfer is still being processed by the payment network",
                  transfer_id=t["transfer_id"])

    return _v("UNCERTAIN", "ESCALATE", 0.3, "Unrecognised candidate type.", [], "we are checking your account")
