"""③ Action Agent – rules verify and execute the AI's recommendation.

Agents never move money: for a money failure they verify the facts and hand a refund ticket to bank staff.
"""
from __future__ import annotations

from ..config import settings
from ..store import Store
from .tools import get_account_limits, get_beneficiary_credit_status, get_ledger_for_transfer, get_session_activity


def _result(status: str, summary: str, checks: list, *, plan: dict | None = None, escalate: str | None = None,
            **extra) -> dict:
    return {"status": status, "summary": summary, "checks": checks, "notification_plan": plan,
            "needs_escalation": escalate is not None, "escalation_reason": escalate, **extra}


def _check(label: str, ok: bool) -> dict:
    return {"check": label, "passed": bool(ok)}


def execute_action(store: Store, candidate: dict, verdict: dict) -> dict:
    action = verdict["recommended_action"]
    conf = verdict["confidence"]
    tid = candidate.get("transfer_id")
    t = store.transfers.get(tid) if tid else None
    payee = store.payees.get((t or {}).get("payee_id") or "", {})

    if action == "NO_ACTION":
        return _result("skipped", "No customer contact needed – activity is legitimate. Logged for audit.",
                       [_check("AI verdict: legitimate activity", verdict["verdict"] == "LEGITIMATE_REPEAT")], outcome="no_action")

    conf_ok = conf >= settings.confidence_threshold
    if action == "ESCALATE" or verdict["verdict"] == "UNCERTAIN":
        return _result("blocked", "AI is not certain – routing to a human specialist.",
                       [_check(f"Confidence ≥ {settings.confidence_threshold}", conf_ok)],
                       escalate="AI verdict uncertain – needs human review",
                       plan={"kind": "UNDER_REVIEW", "facts": _facts(t, payee)})

    if action == "RAISE_REFUND_TICKET":
        led = get_ledger_for_transfer(store, tid)
        ben = get_beneficiary_credit_status(store, tid)
        if verdict["verdict"] == "DUPLICATE_DEBIT":
            fact_ok = led["debits_sharing_same_rrn"] > 1 and ben["beneficiary_credit_count"] <= 1
            kind = "DUPLICATE_REFUND_RAISED"
        else:
            fact_ok = ben["beneficiary_credit_count"] == 0 and led["total_debited"] > 0
            kind = "FAILED_TXN_REFUND_RAISED"
        checks = [_check(f"Confidence ≥ {settings.confidence_threshold}", conf_ok),
                  _check("Ledger confirms extra/uncredited debit", fact_ok),
                  _check("Not already refunded", not led["reversals_posted"])]
        if not all(c["passed"] for c in checks):
            failed = ", ".join(c["check"] for c in checks if not c["passed"])
            return _result("blocked", f"Verification failed ({failed}) – routing to a specialist for review.", checks,
                           escalate=f"Verification failed: {failed}", plan={"kind": "UNDER_REVIEW", "facts": _facts(t, payee)})
        return _result("done", f"Verified – raising a refund ticket for ₹{t['amount']:,.0f}. Bank staff will initiate the refund "
                               "(agents never move money).", checks,
                       plan={"kind": kind, "facts": _facts(t, payee)}, outcome="refund_pending", refund_request=True)

    if action == "RETRY_PROMPT":
        s = get_session_activity(store, candidate["session_id"])
        moved = [x for x in s["transfers_submitted_in_session"] if x["status"] in {"SUCCESS", "PENDING", "DEBITED"}]
        draft = s.get("unsent_draft")
        checks = [_check("No money moved in this session", not moved), _check("Saved transfer details available", bool(draft)),
                  _check(f"Confidence ≥ {settings.confidence_threshold}", conf_ok)]
        if not all(c["passed"] for c in checks):
            return _result("blocked", "Retry would be unsafe – blocked by rule check.", checks,
                           escalate="Retry prompt blocked by safety check", plan={"kind": "UNDER_REVIEW", "facts": {}})
        p = store.payees.get(draft.get("payee_id"), {})
        facts = {"amount": draft.get("amount"), "payee": p.get("name"), "payee_bank": p.get("bank")}
        return _result("done", "Prepared a one-tap retry with the saved transfer details (customer must re-enter MPIN).", checks,
                       plan={"kind": "RETRY_OFFER", "facts": facts,
                             "action": {"type": "RETRY_TRANSFER", "label": "Retry transfer", "payload": {"draft": draft}}},
                       outcome="resolved")

    if action == "CONFIRM_SUCCESS":
        s = get_session_activity(store, candidate["session_id"]) if candidate.get("session_id") else {"transfers_submitted_in_session": []}
        ok = [x for x in s["transfers_submitted_in_session"] if x["status"] == "SUCCESS"]
        checks = [_check("Transfer status is SUCCESS", bool(ok)), _check("Beneficiary credited", bool(ok and ok[0]["beneficiary_credited"]))]
        if not ok:
            return _result("blocked", "Could not verify success – escalating.", checks, escalate="Success not verifiable",
                           plan={"kind": "UNDER_REVIEW", "facts": {}})
        tt = store.transfers[ok[0]["transfer_id"]]
        pp = store.payees.get(tt["payee_id"], {})
        return _result("done", f"Verified {tt['id']} succeeded – confirming to customer and advising NOT to retry.", checks,
                       plan={"kind": "TRANSFER_CONFIRMED", "facts": _facts(tt, pp),
                             "action": {"type": "VIEW_HISTORY", "label": "View receipt", "payload": {"transfer_id": tt["id"]}}},
                       outcome="resolved")

    if action == "REASSURE_PENDING":
        pending_id = verdict.get("transfer_id") or tid
        if not pending_id and candidate.get("session_id"):
            s = get_session_activity(store, candidate["session_id"])
            pending_id = next((x["transfer_id"] for x in s["transfers_submitted_in_session"] if x["status"] == "PENDING"), None)
        tt = store.transfers.get(pending_id or "")
        if tt and tt["status"] == "SUCCESS":
            # The switch confirmed while we were reasoning – just confirm completion.
            pp = store.payees.get(tt["payee_id"], {})
            return _result("done", "Switch confirmed the transfer meanwhile – confirming completion to the customer.",
                           [_check("Transfer status re-checked: SUCCESS", True)],
                           plan={"kind": "PENDING_COMPLETED", "facts": _facts(tt, pp)}, outcome="resolved")
        checks = [_check("Transfer status is PENDING", bool(tt and tt["status"] == "PENDING"))]
        if not tt or tt["status"] != "PENDING":
            return _result("blocked", "Transfer is no longer pending – escalating for review.", checks,
                           escalate="Pending state not confirmed", plan={"kind": "UNDER_REVIEW", "facts": {}})
        pp = store.payees.get(tt["payee_id"], {})
        return _result("done", "Placed transfer on watch; customer will be told not to retry and auto-notified on completion.", checks,
                       plan={"kind": "PENDING_REASSURE", "facts": _facts(tt, pp)}, outcome="watching", watch_transfer_id=tt["id"])

    if action == "OFFER_LIMIT_INCREASE":
        lim = get_account_limits(store, candidate["customer_id"])
        suggested = verdict.get("suggested_daily_limit") or 0
        needed = lim["used_today"] + (t["amount"] if t else 0)
        checks = [_check("Decline code is LIMIT_EXCEEDED", bool(t and t["decline_code"] == "LIMIT_EXCEEDED")),
                  _check("Balance covers the amount", bool(t and lim["balance"] >= t["amount"])),
                  _check(f"Suggested limit within self-service max ₹{lim['max_self_service_limit']:,.0f}",
                         needed <= suggested <= lim["max_self_service_limit"])]
        if not all(c["passed"] for c in checks):
            return _result("blocked", "Limit offer failed rule checks.", checks, escalate="Limit offer not allowed",
                           plan={"kind": "UNDER_REVIEW", "facts": _facts(t, payee)})
        draft = {"payee_id": t["payee_id"], "amount": t["amount"], "note": t["note"], "mode": t["mode"]}
        return _result("done", f"Offering a self-service daily limit increase to ₹{suggested:,.0f} (MPIN required).", checks,
                       plan={"kind": "LIMIT_OFFER", "facts": {**_facts(t, payee), "current_limit": lim["daily_limit"], "new_limit": suggested},
                             "action": {"type": "RAISE_LIMIT", "label": f"Raise limit to ₹{suggested:,.0f}",
                                        "payload": {"new_limit": suggested, "draft": draft}}},
                       outcome="resolved")

    if action == "INFORM_CUSTOMER":
        lim = get_account_limits(store, candidate["customer_id"])
        return _result("done", "Informing customer of the decline reason and available balance.", [_check("Decline verified", bool(t))],
                       plan={"kind": "INSUFFICIENT_FUNDS", "facts": {**_facts(t, payee), "balance": lim["balance"]}}, outcome="resolved")

    if action == "RAISE_RECALL_REQUEST":
        return _result("done", "Beneficiary received both payments – recall request needs ops follow-up.", [_check("Recall path chosen", True)],
                       escalate="Recall request to beneficiary bank required", plan={"kind": "RECALL_REFUND_RAISED", "facts": _facts(t, payee)})

    return _result("blocked", f"Unknown action {action}", [], escalate=f"Unknown action {action}", plan=None)


def _facts(t: dict | None, payee: dict) -> dict:
    if not t:
        return {}
    return {"amount": t["amount"], "payee": payee.get("name"), "payee_bank": payee.get("bank"), "transfer_id": t["id"],
            "rrn": t["rrn"], "mode": t["mode"]}
