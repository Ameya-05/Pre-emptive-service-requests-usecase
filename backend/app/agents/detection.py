"""① Detection Agent – fast deterministic rules over the transaction + telemetry stream (no LLM)."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from ..store import Store
from ..utils import now, parse

DUPLICATE_WINDOW_MIN = 10
CRASH_WINDOW_MIN = 15
TRANSFER_SCREENS = {"PAYMENT_SUBMIT", "PAYMENT_PROCESSING", "TRANSFER_STATUS", "REVIEW", "MPIN"}


def detect(store: Store, event: dict) -> list[dict]:
    etype = event["type"]
    if etype in {"TRANSFER_COMPLETED", "TRANSFER_FAILED"}:
        return _check_transfer(store, store.transfers[event["transfer_id"]])
    if etype == "TRANSFER_DECLINED":
        t = store.transfers[event["transfer_id"]]
        return [_candidate("TRANSACTION_DECLINED", f"Transfer declined ({t['decline_code']})", t,
                           f"Decline code {t['decline_code']} on a customer-initiated transfer",
                           {"decline_code": t["decline_code"], "amount": t["amount"]})]
    if etype == "TRANSFER_PENDING":
        t = store.transfers[event["transfer_id"]]
        return [_candidate("TRANSFER_PENDING", "Transfer stuck pending at switch", t,
                           "Transfer status PENDING after switch round-trip", {"amount": t["amount"]})]
    if etype == "APP_CRASH":
        return _check_crashes(store, event)
    return []


def _candidate(kind: str, title: str, t: dict | None, rule: str, facts: dict, **extra) -> dict:
    return {"type": kind, "title": title, "customer_id": (t or {}).get("customer_id", extra.get("customer_id")),
            "transfer_id": (t or {}).get("id"), "session_id": (t or {}).get("session_id", extra.get("session_id")),
            "rule": rule, "facts": facts, **{k: v for k, v in extra.items() if k not in {"customer_id", "session_id"}}}


def _check_transfer(store: Store, t: dict) -> list[dict]:
    debits = [e for e in store.ledger if e["transfer_id"] == t["id"] and e["account_id"] == t["from_account"] and e["type"] == "DEBIT"]
    rrn_counts = Counter(e["rrn"] for e in debits)

    # Rule 1: one transfer, same RRN debited more than once
    if rrn_counts and max(rrn_counts.values()) > 1:
        return [_candidate("DUPLICATE_DEBIT_SUSPECTED", "Possible duplicate debit", t,
                           f"{len(debits)} debits with the same RRN {t['rrn']} for one transfer",
                           {"amount": t["amount"], "debit_count": len(debits)})]

    # Rule 2: customer debited, transfer failed, beneficiary not credited, no reversal
    if t["status"] == "FAILED" and debits and not t["beneficiary_credited"]:
        return [_candidate("DEBITED_NOT_CREDITED_SUSPECTED", "Debited but not credited", t,
                           "Transfer FAILED after customer debit; no beneficiary credit, no reversal",
                           {"amount": t["amount"], "failure_reason": t["failure_reason"]})]

    # Rule 3: same payee + same amount within the window, different transfer
    if t["status"] == "SUCCESS":
        cutoff = parse(t["created_at"]) - timedelta(minutes=DUPLICATE_WINDOW_MIN)
        twins = [o for o in store.transfers.values()
                 if o["id"] != t["id"] and o["customer_id"] == t["customer_id"] and o["payee_id"] == t["payee_id"]
                 and o["amount"] == t["amount"] and o["status"] == "SUCCESS" and not o.get("seeded")
                 and cutoff <= parse(o["created_at"]) <= parse(t["created_at"])]
        if twins:
            other = twins[-1]
            return [_candidate("POSSIBLE_DUPLICATE_TRANSFER", "Two identical transfers in 10 minutes", t,
                               f"Same payee and amount ({t['amount']:.0f}) as {other['id']} within {DUPLICATE_WINDOW_MIN} min",
                               {"amount": t["amount"], "other_transfer": other["id"]}, related_transfer_id=other["id"])]
    return []


def _check_crashes(store: Store, event: dict) -> list[dict]:
    cutoff = now() - timedelta(minutes=CRASH_WINDOW_MIN)
    recent = [c for c in store.crashes if c["customer_id"] == event["customer_id"] and c["incident_id"] is None
              and c["screen"] in TRANSFER_SCREENS and parse(c["ts"]) >= cutoff]
    if len(recent) < 2:
        return []
    for c in recent:
        c["incident_id"] = "pending"  # claimed; orchestrator sets the real id
    session_id = recent[-1]["session_id"]
    return [_candidate("REPEATED_APP_CRASH", f"App crashed {len(recent)}× during fund transfer", None,
                       f"{len(recent)} crashes on transfer screens within {CRASH_WINDOW_MIN} min",
                       {"crash_ids": [c["id"] for c in recent], "screens": [c["screen"] for c in recent],
                        "app_version": recent[-1]["app_version"]},
                       customer_id=event["customer_id"], session_id=session_id)]
