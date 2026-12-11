"""⑤ Ticket / Escalation Agent – every money failure gets a ticket with the full transaction record.

Agents never refund. Every ticket stays OPEN in the bank-staff queue until an employee acts on it:
* Verified money failure -> refund ticket (P1); staff initiate the refund, customer is told 3-5 working days.
* AI unsure / verification failed / recall needed -> review ticket with an AI-written hand-over.
* Refund approval: amount above REFUND_MANAGER_THRESHOLD -> branch manager approves or rejects;
  at or below it -> any bank staff member initiates it.
"""
from __future__ import annotations

import json

from ..config import REFUND_MANAGER_THRESHOLD
from ..llm import LLMError, llm
from ..store import Store
from ..utils import add_working_days, inr, iso, now, step

MONEY_FAILURES = {"DUPLICATE_DEBIT", "DEBITED_NOT_CREDITED", "DUPLICATE_PAYMENT_TO_BENEFICIARY"}
CATEGORY = {
    "DUPLICATE_DEBIT": "Duplicate debit",
    "DEBITED_NOT_CREDITED": "Debited – not credited",
    "DUPLICATE_PAYMENT_TO_BENEFICIARY": "Duplicate payment to beneficiary",
}

SYSTEM = """You are the Escalation Agent at NovaBank. Write a ticket for an operations specialist.
Be factual and brief; use only the facts given. The issue was detected PROACTIVELY by NovaBank's monitoring – the customer
has NOT contacted the bank or reported anything. Return JSON:
{"title": "<= 80 chars", "summary": "3-4 sentences: what happened, what the AI already tried, why it needs a human",
 "next_steps": ["2-4 concrete steps for the specialist"]}"""


def needs_ticket(verdict: dict, action: dict) -> bool:
    """Tickets are raised only for failures: money that moved wrongly, or anything a human must handle."""
    return action["needs_escalation"] or (verdict["verdict"] in MONEY_FAILURES and action["status"] == "done")


def transaction_details(store: Store, transfer_id: str | None) -> dict | None:
    t = store.transfers.get(transfer_id or "")
    if not t:
        return None
    payee = store.payees.get(t["payee_id"] or "", {})
    acct = store.accounts[t["from_account"]]
    cust = store.customers.get(t["customer_id"], {})
    rows = [e for e in store.ledger if e["transfer_id"] == t["id"]]
    debits = [e for e in rows if e["account_id"] == t["from_account"] and e["type"] == "DEBIT"]
    refunds = [e for e in rows if e["account_id"] == t["from_account"] and e["category"] == "reversal"]
    credits = [e for e in rows if e["account_id"] == payee.get("account_id") and e["type"] == "CREDIT"]
    total_debited = sum(e["amount"] for e in debits)
    should_have_paid = t["amount"] if credits else 0.0
    refunded = sum(e["amount"] for e in refunds)
    return {
        "transfer_id": t["id"], "rrn": t["rrn"], "mode": t["mode"], "channel": t["channel"], "amount": t["amount"],
        "note": t["note"], "status": t["status"], "failure_reason": t["failure_reason"], "initiated_at": t["created_at"],
        "session_id": t["session_id"], "authorised_with_mpin": t["mpin_verified"],
        "customer": cust.get("name"), "customer_id": t["customer_id"], "customer_phone": cust.get("phone"),
        "from_account": f"{acct['bank']} {acct['type']} {acct['number_masked']}", "from_ifsc": acct.get("ifsc"),
        "beneficiary": payee.get("name"), "beneficiary_bank": payee.get("bank"),
        "beneficiary_account": payee.get("account_masked"), "beneficiary_ifsc": payee.get("ifsc"),
        "debits": [{"ledger_id": e["id"], "amount": e["amount"], "ts": e["ts"], "rrn": e["rrn"]} for e in debits],
        "total_debited": total_debited,
        "beneficiary_credits": [{"ledger_id": e["id"], "amount": e["amount"], "ts": e["ts"]} for e in credits],
        "refunds": [{"ledger_id": e["id"], "amount": e["amount"], "ts": e["ts"], "description": e["description"]} for e in refunds],
        "total_refunded": refunded,
        "excess_debit_outstanding": round(max(0.0, total_debited - should_have_paid - refunded), 2),
    }


async def raise_ticket(store: Store, incident: dict, candidate: dict, verdict: dict, action: dict) -> dict:
    tx = transaction_details(store, candidate.get("transfer_id"))
    review = action["needs_escalation"]  # False = verified refund request; True = needs specialist judgement
    money = verdict["verdict"] in MONEY_FAILURES
    ts = iso(now())
    timeline = [
        {"ts": incident["created_at"], "actor": "Detection Agent", "event": candidate["rule"]},
        {"ts": ts, "actor": "Reasoning Agent", "event": f"Verdict {verdict['verdict']} ({verdict['confidence']:.0%}): {verdict['reasoning'][:220]}"},
        {"ts": ts, "actor": "Action Agent", "event": action["summary"]},
    ]

    content, engine = None, "template"
    if review and llm.available:  # AI-written hand-over only where a specialist must judge (saves tokens)
        facts = {"incident": incident["id"], "issue": candidate["title"], "transaction": tx, "ai_verdict": verdict["verdict"],
                 "ai_confidence": verdict["confidence"], "ai_reasoning": verdict["reasoning"],
                 "action_attempted": action["summary"], "escalation_reason": action["escalation_reason"]}
        try:
            data = await llm.json_completion(SYSTEM, json.dumps(facts, default=str), temperature=0.2, max_tokens=1500)
            if isinstance(data.get("title"), str) and isinstance(data.get("summary"), str):
                steps = data.get("next_steps") if isinstance(data.get("next_steps"), list) else []
                content = {"title": data["title"][:100], "summary": data["summary"][:700],
                           "next_steps": [str(s)[:160] for s in steps][:4]}
                engine = "groq"
        except LLMError:
            pass
    if content is None:
        content = _template(candidate, verdict, action, tx, review)

    priority = "P1" if money else "P2"
    ticket_id = store.next_id("TKT", 1001)
    refund = new_refund(ticket_id, tx["amount"], review) if tx else None
    route = (f"Routed to branch manager – refund above {inr(REFUND_MANAGER_THRESHOLD)} needs manager approval"
             if refund and refund["approval_level"] == "manager" else "Routed to bank staff queue")
    ticket = {
        "id": ticket_id,
        "category": CATEGORY.get(verdict["verdict"], candidate["title"]),
        "priority": priority,
        "status": "OPEN",
        "requires_human": True,
        "refund_request": not review,
        "created_at": ts,
        "sla": "Refund within 3–5 working days" if not review else ("4 hours" if money else "24 hours"),
        "resolved_at": None, "resolved_by": None, "resolution": None,
        "customer_id": candidate["customer_id"], "customer_name": store.customers[candidate["customer_id"]]["name"],
        "transfer_id": tx["transfer_id"] if tx else None, "amount": tx["amount"] if tx else None,
        "incident_id": incident["id"],
        "reason": action.get("escalation_reason") or "Verified money failure – refund to be initiated by bank staff",
        "engine": engine, "ai_verdict": verdict["verdict"], "ai_confidence": verdict["confidence"],
        "ai_reasoning": verdict["reasoning"], "evidence": verdict.get("evidence", []),
        "transaction": tx, "refund_ref": None, "refund_error": None, "refund": refund,
        "approval_level": refund["approval_level"] if refund else "staff",
        "timeline": timeline + [{"ts": ts, "actor": "Ticket Agent",
                                 "event": f"Ticket opened ({priority})" +
                                          (" – refund to be initiated by an employee" if not review else " – specialist review")},
                                {"ts": ts, "actor": "Ticket Agent", "event": route}],
        **content,
    }
    store.tickets[ticket["id"]] = ticket
    return ticket


def new_refund(ticket_id: str, amount: float, review: bool) -> dict:
    """Refund tracker shared by the customer app and the bank screens (labels are customer-safe: no staff names).
    REQUESTED -> INITIATED -> PROCESSING -> CREDITED, or REQUESTED -> REJECTED."""
    first = (step("REQUESTED", "Case raised – a specialist is checking it", detail=f"Ref {ticket_id}") if review else
             step("REQUESTED", "Refund request raised", detail=f"Ref {ticket_id} · raised by NovaBank – you didn't need to report it"))
    return {
        "ticket_id": ticket_id, "status": "REQUESTED", "amount": amount,
        "approval_level": "manager" if amount > REFUND_MANAGER_THRESHOLD else "staff",
        "requested_at": first["ts"], "expected_by": iso(add_working_days(now(), 5)),
        "initiated_by": None, "initiated_role": None, "initiated_at": None, "reversal_id": None, "credited_at": None,
        "rejected_by": None, "rejected_reason": None, "timeline": [first],
    }


def _template(candidate: dict, verdict: dict, action: dict, tx: dict | None, review: bool) -> dict:
    amount = inr(tx["amount"]) if tx else ""
    who = tx["customer"] if tx else "Customer"
    if not review and tx:
        return {
            "title": f"{CATEGORY.get(verdict['verdict'], candidate['title'])} – refund {amount} to {who}",
            "summary": f"Monitoring detected {candidate['title'].lower()} on {tx['transfer_id']} (RRN {tx['rrn']}) for {who}. "
                       f"AI verdict {verdict['verdict']} at {verdict['confidence']:.0%} confidence; ledger checks confirm {amount} is owed "
                       "to the customer. No money has been moved by the agents. The customer has been told the refund will "
                       "be credited within 3–5 working days.",
            "next_steps": [f"Verify the debit entries for RRN {tx['rrn']} in CBS", f"Initiate the refund of {amount} to {tx['from_account']}",
                           "Click “Initiate refund” – the customer is notified automatically"],
        }
    return {
        "title": f"{candidate['title']} – {amount} – {action['escalation_reason']}"[:100],
        "summary": f"Monitoring detected {candidate['title'].lower()} on {tx['transfer_id'] if tx else 'session'} for {who}. "
                   f"AI verdict {verdict['verdict']} ({verdict['confidence']:.0%}). {action['summary']} Needs specialist action.",
        "next_steps": ["Verify ledger entries for the RRN in CBS", "Raise a recall with the beneficiary bank if needed",
                       "Click “Initiate refund” once confirmed – the customer is notified automatically"],
    }
