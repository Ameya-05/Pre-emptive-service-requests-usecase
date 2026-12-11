"""Mock fund-transfer engine: state machine + presenter fault injection + idempotency.

States: INITIATED -> DEBITED -> SUCCESS | FAILED | PENDING -> SUCCESS ; DECLINED ; REVERSED
Every state change is also recorded in t["timeline"] (customer-facing payment tracker).
"""
from __future__ import annotations

import asyncio
import logging

from .config import DEMO_MPIN, PRIMARY_ACCOUNT, PRIMARY_CUSTOMER, settings
from .events import EventBus, Hub
from .store import CRASH_FAULTS, ONE_SHOT_TRANSFER_FAULTS, Store
from .utils import inr, iso, new_rrn, now, step

log = logging.getLogger("novabank.engine")


class TransferError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def public_transfer(store: Store, t: dict) -> dict:
    """Transfer as the customer's app sees it: payment tracker + the refund tracker of its ticket, if any."""
    payee = store.payees.get(t["payee_id"] or "", {})
    ticket = next((tk for tk in store.tickets.values() if tk.get("transfer_id") == t["id"] and tk.get("refund")), None)
    timeline = t.get("timeline") or [  # seeded history has no recorded steps
        step("INITIATED", "Payment initiated", ts=t["created_at"]),
        step("DEBITED", "Amount debited from your account", ts=t["created_at"]),
        step("CREDITED", f"Credited to {payee.get('name', 'beneficiary')}", ts=t["created_at"]),
    ]
    return {**t, "payee_name": payee.get("name"), "payee_bank": payee.get("bank"),
            "payee_account": payee.get("account_masked"), "timeline": timeline,
            "refund": ticket["refund"] if ticket else None}


async def create_transfer(store: Store, bus: EventBus, hub: Hub, *, payee_id: str, amount: float, note: str,
                          mode: str, mpin: str, session_id: str, idempotency_key: str) -> dict:
    if mpin != DEMO_MPIN:
        raise TransferError("INVALID_MPIN", "Incorrect MPIN. Please try again.")
    if amount <= 0:
        raise TransferError("INVALID_AMOUNT", "Enter a valid amount.")
    payee = store.payees.get(payee_id)
    if not payee:
        raise TransferError("UNKNOWN_PAYEE", "Payee not found.", 404)

    # Idempotency: the same client request never creates a second transfer.
    if idempotency_key in store.idempotency:
        return public_transfer(store, store.transfers[store.idempotency[idempotency_key]])

    fault = store.fault_mode
    if fault in ONE_SHOT_TRANSFER_FAULTS:
        store.fault_mode = "normal"
    applied_fault = fault if fault not in CRASH_FAULTS else "normal"

    acct = store.accounts[PRIMARY_ACCOUNT]
    tid = store.next_id("TXN", 1001)
    ts = iso(now())
    t = {
        "id": tid, "customer_id": PRIMARY_CUSTOMER, "from_account": PRIMARY_ACCOUNT, "payee_id": payee_id,
        "amount": float(amount), "note": note or "", "mode": mode, "rrn": new_rrn(), "status": "INITIATED",
        "session_id": session_id, "created_at": ts, "updated_at": ts, "fault": applied_fault,
        "mpin_verified": True, "seeded": False, "decline_code": None, "failure_reason": None,
        "beneficiary_credited": False, "channel": "mobile_app",
        "timeline": [step("INITIATED", "Payment initiated", detail=f"{mode} · authorised with MPIN", ts=ts)],
    }
    store.transfers[tid] = t
    store.idempotency[idempotency_key] = tid

    # ---- business-rule declines
    used = store.used_today(PRIMARY_ACCOUNT)
    if used + amount > acct["daily_limit"]:
        _finish(t, "DECLINED", decline_code="LIMIT_EXCEEDED",
                failure_reason=f"Daily transfer limit exceeded (limit {acct['daily_limit']:.0f}, used today {used:.0f})")
        t["timeline"].append(step("DECLINED", "Declined – above your daily transfer limit", "failed",
                                  "No money was debited"))
        bus.publish("TRANSFER_DECLINED", transfer_id=tid, customer_id=PRIMARY_CUSTOMER)
        await hub.refresh()
        return public_transfer(store, t)
    if amount > acct["balance"]:
        _finish(t, "DECLINED", decline_code="INSUFFICIENT_FUNDS", failure_reason="Insufficient balance")
        t["timeline"].append(step("DECLINED", "Declined – insufficient balance", "failed", "No money was debited"))
        bus.publish("TRANSFER_DECLINED", transfer_id=tid, customer_id=PRIMARY_CUSTOMER)
        await hub.refresh()
        return public_transfer(store, t)

    if settings.demo_pacing:
        await asyncio.sleep(1.2)  # switch round-trip, so the processing spinner is visible

    desc = f"Transfer to {payee['name']}"
    store.post_ledger(PRIMARY_ACCOUNT, "DEBIT", amount, desc, rrn=t["rrn"], transfer_id=tid)
    t["status"] = "DEBITED"
    t["timeline"].append(step("DEBITED", "Amount debited from your account", detail=inr(amount)))
    if applied_fault == "double_debit":
        # Switch timed out waiting for CBS, retried with the same RRN -> customer debited twice.
        store.post_ledger(PRIMARY_ACCOUNT, "DEBIT", amount, desc, rrn=t["rrn"], transfer_id=tid)
        t["timeline"].append(step("DEBITED_AGAIN", "Debited a second time (duplicate)", "failed",
                                  f"Extra {inr(amount)} taken with the same reference"))
    t["timeline"].append(step("SENT", f"Sent to {payee['bank']}", detail=f"{mode} · RRN {t['rrn']}"))

    if applied_fault == "debit_no_credit":
        _finish(t, "FAILED", failure_reason=f"Beneficiary bank ({payee['bank']}) did not respond – timeout")
        t["timeline"].append(step("FAILED", f"Not credited – {payee['bank']} did not respond", "failed",
                                  "Your money is safe and will be returned to your account"))
        bus.publish("TRANSFER_FAILED", transfer_id=tid, customer_id=PRIMARY_CUSTOMER)
    elif applied_fault == "pending":
        _finish(t, "PENDING", failure_reason="Awaiting confirmation from payment switch")
        t["timeline"].append(step("PROCESSING", "Processing – awaiting confirmation", "pending",
                                  "Your money is safe – please don't send it again"))
        bus.publish("TRANSFER_PENDING", transfer_id=tid, customer_id=PRIMARY_CUSTOMER)
        asyncio.create_task(_resolve_pending_later(store, bus, hub, tid, store.generation))
    else:
        _credit_beneficiary(store, t)
        _finish(t, "SUCCESS")
        bus.publish("TRANSFER_COMPLETED", transfer_id=tid, customer_id=PRIMARY_CUSTOMER)

    await hub.refresh()
    return public_transfer(store, t)


def _finish(t: dict, status: str, *, decline_code: str | None = None, failure_reason: str | None = None) -> None:
    t["status"] = status
    t["decline_code"] = decline_code
    t["failure_reason"] = failure_reason
    t["updated_at"] = iso(now())


def _credit_beneficiary(store: Store, t: dict) -> None:
    payee = store.payees[t["payee_id"]]
    if payee.get("account_id") in store.accounts:
        store.post_ledger(payee["account_id"], "CREDIT", t["amount"], "Received from Priya Sharma (NovaBank)",
                          rrn=t["rrn"], transfer_id=t["id"])
    t["beneficiary_credited"] = True
    t["credited_at"] = iso(now())
    for s in t.get("timeline", []):  # a pending "processing" step is now complete
        if s["state"] == "pending":
            s["state"] = "done"
    t.setdefault("timeline", []).append(step("CREDITED", f"Credited to {payee['name']}", detail=payee["bank"]))


async def _resolve_pending_later(store: Store, bus: EventBus, hub: Hub, tid: str, generation: int) -> None:
    await asyncio.sleep(settings.pending_resolve_seconds)
    if store.generation != generation or tid not in store.transfers:
        return  # demo was reset meanwhile
    t = store.transfers[tid]
    if t["status"] != "PENDING":
        return
    _credit_beneficiary(store, t)
    _finish(t, "SUCCESS")
    bus.publish("TRANSFER_RESOLVED", transfer_id=tid, customer_id=t["customer_id"])
    await hub.refresh()


def record_crash(store: Store, bus: EventBus, *, session_id: str, screen: str, draft: dict | None) -> dict:
    crash = {"id": store.next_id("CRASH", 1), "customer_id": PRIMARY_CUSTOMER, "session_id": session_id,
             "screen": screen, "draft": draft, "ts": iso(now()), "incident_id": None,
             "error": "java.lang.IllegalStateException: Fragment not attached (PaymentStatusFragment)",
             "app_version": "NovaBank 6.4.2 (Android 14)"}
    store.crashes.append(crash)
    session_crashes = [c for c in store.crashes if c["session_id"] == session_id]
    if store.fault_mode in CRASH_FAULTS and len(session_crashes) >= 2:
        store.fault_mode = "normal"  # the app "recovers" after the second crash
    bus.publish("APP_CRASH", crash_id=crash["id"], session_id=session_id, customer_id=PRIMARY_CUSTOMER)
    return crash


def reverse_extra_debit(store: Store, transfer_id: str, reason: str) -> dict:
    """Mock CBS refund API, called only when bank staff initiate a refund from a ticket.
    Idempotent per transfer – a transfer can never be refunded twice."""
    key = f"REV-{transfer_id}"
    if key in store.reversals:
        return {"ok": True, "already_done": True, **store.reversals[key]}
    t = store.transfers[transfer_id]
    entry = store.post_ledger(t["from_account"], "CREDIT", t["amount"], f"Reversal – {reason}",
                              rrn=t["rrn"], transfer_id=transfer_id, category="reversal")
    if t["status"] == "FAILED":
        t["status"] = "REVERSED"
        t["updated_at"] = iso(now())
    record = {"reversal_id": key, "ledger_id": entry["id"], "amount": t["amount"], "ts": entry["ts"]}
    store.reversals[key] = record
    return {"ok": True, "already_done": False, **record}
