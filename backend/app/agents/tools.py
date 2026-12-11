"""Read-only investigation tools the Reasoning Agent can call (LLM tool-calling and rule fallback share them)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from ..config import MAX_DAILY_LIMIT
from ..store import Store
from ..utils import now, parse


def get_transfer(store: Store, transfer_id: str) -> dict:
    t = store.transfers.get(transfer_id)
    if not t:
        return {"error": f"transfer {transfer_id} not found"}
    payee = store.payees.get(t["payee_id"] or "", {})
    return {
        "transfer_id": t["id"], "status": t["status"], "amount": t["amount"], "mode": t["mode"],
        "payee": payee.get("name"), "payee_id": t["payee_id"], "beneficiary_bank": payee.get("bank"),
        "note": t["note"], "rrn": t["rrn"], "session_id": t["session_id"], "created_at": t["created_at"],
        "authorised_with_mpin": t["mpin_verified"], "decline_code": t["decline_code"],
        "failure_reason": t["failure_reason"], "channel": t["channel"],
    }


def get_ledger_for_transfer(store: Store, transfer_id: str) -> dict:
    t = store.transfers.get(transfer_id)
    if not t:
        return {"error": f"transfer {transfer_id} not found"}
    rows = [e for e in store.ledger if e["transfer_id"] == transfer_id and e["account_id"] == t["from_account"]]
    debits = [e for e in rows if e["type"] == "DEBIT"]
    reversals = [e for e in rows if e["category"] == "reversal"]
    rrn_counts = Counter(e["rrn"] for e in debits)
    return {
        "transfer_id": transfer_id,
        "customer_debits": [{"ledger_id": e["id"], "amount": e["amount"], "rrn": e["rrn"], "ts": e["ts"]} for e in debits],
        "debit_count": len(debits),
        "debits_sharing_same_rrn": max(rrn_counts.values()) if rrn_counts else 0,
        "reversals_posted": [{"ledger_id": e["id"], "amount": e["amount"], "ts": e["ts"]} for e in reversals],
        "total_debited": sum(e["amount"] for e in debits),
        "net_debited_after_reversals": sum(e["amount"] for e in debits) - sum(e["amount"] for e in reversals),
    }


def get_beneficiary_credit_status(store: Store, transfer_id: str) -> dict:
    t = store.transfers.get(transfer_id)
    if not t:
        return {"error": f"transfer {transfer_id} not found"}
    payee = store.payees.get(t["payee_id"] or "", {})
    credits = [e for e in store.ledger if e["transfer_id"] == transfer_id and e["account_id"] == payee.get("account_id")
               and e["type"] == "CREDIT"]
    bank_response = "CREDITED" if credits else ("TIMEOUT" if t["status"] in {"FAILED", "REVERSED"} else
                                                "AWAITING_CONFIRMATION" if t["status"] == "PENDING" else "NOT_SENT")
    return {"transfer_id": transfer_id, "beneficiary_bank": payee.get("bank"), "beneficiary_credit_count": len(credits),
            "credited_amount": sum(e["amount"] for e in credits), "beneficiary_bank_response": bank_response}


def get_recent_transfers(store: Store, customer_id: str, payee_id: str | None = None, minutes: int = 30) -> dict:
    cutoff = now() - timedelta(minutes=minutes)
    rows = [t for t in store.transfers.values() if t["customer_id"] == customer_id and parse(t["created_at"]) >= cutoff
            and (payee_id is None or t["payee_id"] == payee_id)]
    rows.sort(key=lambda t: t["created_at"])
    return {"window_minutes": minutes, "transfers": [
        {"transfer_id": t["id"], "amount": t["amount"], "payee_id": t["payee_id"], "note": t["note"],
         "status": t["status"], "session_id": t["session_id"], "rrn": t["rrn"], "created_at": t["created_at"],
         "authorised_with_mpin": t["mpin_verified"]} for t in rows]}


def get_session_activity(store: Store, session_id: str) -> dict:
    crashes = [c for c in store.crashes if c["session_id"] == session_id]
    transfers = [t for t in store.transfers.values() if t["session_id"] == session_id]
    draft = next((c["draft"] for c in reversed(crashes) if c.get("draft")), None)
    return {
        "session_id": session_id,
        "app_crashes": [{"crash_id": c["id"], "screen": c["screen"], "ts": c["ts"], "error": c["error"]} for c in crashes],
        "transfers_submitted_in_session": [
            {"transfer_id": t["id"], "status": t["status"], "amount": t["amount"], "payee_id": t["payee_id"],
             "beneficiary_credited": t["beneficiary_credited"]} for t in transfers],
        "unsent_draft": draft,
    }


def get_active_mandates(store: Store, customer_id: str) -> dict:
    return {"mandates": [m for m in store.mandates if m["customer_id"] == customer_id and m["status"] == "ACTIVE"]}


def get_customer_payment_pattern(store: Store, customer_id: str, payee_id: str) -> dict:
    hist = [t for t in store.transfers.values() if t["customer_id"] == customer_id and t["payee_id"] == payee_id
            and t.get("seeded")]
    per_day: dict[str, list] = defaultdict(list)
    for t in hist:
        per_day[t["created_at"][:10]].append(t)
    multi_days = [d for d, ts in per_day.items() if len(ts) > 1]
    amounts = Counter(t["amount"] for t in hist)
    return {
        "payee_id": payee_id, "transfers_last_180_days": len(hist),
        "days_with_multiple_transfers_to_payee": len(multi_days),
        "common_amounts": [a for a, _ in amounts.most_common(4)],
        "recent_notes": [t["note"] for t in sorted(hist, key=lambda t: t["created_at"])[-6:]],
    }


def get_account_limits(store: Store, customer_id: str) -> dict:
    acct = next(a for a in store.accounts.values() if a["customer_id"] == customer_id)
    return {"balance": acct["balance"], "daily_limit": acct["daily_limit"],
            "used_today": store.used_today(acct["id"]), "max_self_service_limit": MAX_DAILY_LIMIT}


TOOLS = {
    "get_transfer": get_transfer,
    "get_ledger_for_transfer": get_ledger_for_transfer,
    "get_beneficiary_credit_status": get_beneficiary_credit_status,
    "get_recent_transfers": get_recent_transfers,
    "get_session_activity": get_session_activity,
    "get_active_mandates": get_active_mandates,
    "get_customer_payment_pattern": get_customer_payment_pattern,
    "get_account_limits": get_account_limits,
}

_S = {"type": "string"}
TOOL_SCHEMAS = [
    {"type": "function", "function": {"name": "get_transfer", "description": "Fetch a transfer's status, amount, payee, RRN, session and decline/failure details.",
                                      "parameters": {"type": "object", "properties": {"transfer_id": _S}, "required": ["transfer_id"]}}},
    {"type": "function", "function": {"name": "get_ledger_for_transfer", "description": "Customer-side ledger debits and reversals posted for a transfer, including how many debits share the same RRN.",
                                      "parameters": {"type": "object", "properties": {"transfer_id": _S}, "required": ["transfer_id"]}}},
    {"type": "function", "function": {"name": "get_beneficiary_credit_status", "description": "Whether (and how many times) the beneficiary bank credited the payee for this transfer.",
                                      "parameters": {"type": "object", "properties": {"transfer_id": _S}, "required": ["transfer_id"]}}},
    {"type": "function", "function": {"name": "get_recent_transfers", "description": "Customer's transfers in the last N minutes, optionally for one payee.",
                                      "parameters": {"type": "object", "properties": {"customer_id": _S, "payee_id": _S, "minutes": {"type": "integer"}}, "required": ["customer_id"]}}},
    {"type": "function", "function": {"name": "get_session_activity", "description": "App crashes and transfers submitted within one mobile-app session, plus any unsent transfer draft.",
                                      "parameters": {"type": "object", "properties": {"session_id": _S}, "required": ["session_id"]}}},
    {"type": "function", "function": {"name": "get_active_mandates", "description": "Active SIP / AutoPay / standing-instruction mandates for the customer.",
                                      "parameters": {"type": "object", "properties": {"customer_id": _S}, "required": ["customer_id"]}}},
    {"type": "function", "function": {"name": "get_customer_payment_pattern", "description": "6-month behaviour toward a payee: frequency, common amounts, days with multiple transfers, notes.",
                                      "parameters": {"type": "object", "properties": {"customer_id": _S, "payee_id": _S}, "required": ["customer_id", "payee_id"]}}},
    {"type": "function", "function": {"name": "get_account_limits", "description": "Balance, daily transfer limit, amount used today and maximum self-service limit.",
                                      "parameters": {"type": "object", "properties": {"customer_id": _S}, "required": ["customer_id"]}}},
]


def call_tool(store: Store, name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if not fn:
        return {"error": f"unknown tool {name}"}
    try:
        return fn(store, **args)
    except TypeError as exc:
        return {"error": f"bad arguments for {name}: {exc}"}
