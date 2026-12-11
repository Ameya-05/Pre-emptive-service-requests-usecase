"""Executive impact metrics (illustrative business assumptions come from .env)."""
from __future__ import annotations

from collections import Counter

from .config import settings
from .store import Store
from .utils import parse

KIND_LABELS = {
    "DUPLICATE_DEBIT_SUSPECTED": "Duplicate debit",
    "POSSIBLE_DUPLICATE_TRANSFER": "Look-alike duplicate",
    "DEBITED_NOT_CREDITED_SUSPECTED": "Debited, not credited",
    "REPEATED_APP_CRASH": "App crash in transfer",
    "TRANSACTION_DECLINED": "Transaction decline",
    "TRANSFER_PENDING": "Pending transfer",
    "QUARTER_END_OUTREACH": "Quarter-end outreach",
}


def compute(store: Store) -> dict:
    incs = [i for i in store.incidents.values() if i["kind"] != "QUARTER_END_OUTREACH"]
    done = [i for i in incs if i["status"] != "running"]
    refund_tickets = [i for i in done if i.get("refund_request")]  # verified money failures handed to bank staff
    auto_resolved = [i for i in done if i["status"] in {"resolved", "watching"} and not i.get("needs_human")
                     and not i.get("refund_request")]
    escalated = [i for i in done if i.get("needs_human")]
    no_action = [i for i in done if i["status"] == "no_action"]

    notify_times = []
    for i in done:
        n = next((n for n in store.notifications if n["id"] == i.get("notification_id")), None)
        if n:
            notify_times.append((parse(n["ts"]) - parse(i["created_at"])).total_seconds())

    reversal_amount = sum(r["amount"] for r in store.reversals.values())
    # RBI compensation is avoided only once staff have actually posted the refund.
    dnc_refunded = sum(1 for i in refund_tickets if i["kind"] == "DEBITED_NOT_CREDITED_SUSPECTED"
                       and ((store.tickets.get(i.get("ticket_id") or "") or {}).get("refund") or {}).get("status") == "CREDITED")
    penalty_avoided = dnc_refunded * settings.penalty_per_day * settings.penalty_days_avoided
    tickets_avoided = len(auto_resolved) + len(refund_tickets)  # customer told proactively, with a reference
    savings = tickets_avoided * settings.cost_per_complaint + penalty_avoided
    certs = len(store.certificates)

    return {
        "issues_detected": len(incs),
        "auto_resolved": len(auto_resolved),
        "refund_tickets": len(refund_tickets),
        "escalated": len(escalated),
        "false_alarms_prevented": len(no_action),
        "customers_notified": len(store.notifications),
        "avg_seconds_to_notify": round(sum(notify_times) / len(notify_times), 1) if notify_times else None,
        "complaints_avoided": tickets_avoided,
        "money_restored": reversal_amount,
        "penalty_avoided": penalty_avoided,
        "estimated_savings": savings,
        "certificates_sent": certs,
        "tickets_raised": len(store.tickets),
        "tickets_open": sum(1 for t in store.tickets.values() if t["status"] == "OPEN"),
        "by_type": [{"type": KIND_LABELS.get(k, k), "count": v} for k, v in Counter(i["kind"] for i in incs).most_common()],
        "outcomes": [
            {"label": "Auto-resolved", "count": len(auto_resolved)},
            {"label": "Refund ticket raised for staff", "count": len(refund_tickets)},
            {"label": "Escalated with context", "count": len(escalated)},
            {"label": "False alarm prevented", "count": len(no_action)},
        ],
        "assumptions": {"cost_per_complaint": settings.cost_per_complaint, "penalty_per_day": settings.penalty_per_day,
                        "penalty_days_avoided": settings.penalty_days_avoided},
    }
