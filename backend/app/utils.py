from datetime import datetime, timedelta, timezone
import random


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def inr(amount: float) -> str:
    """Format a rupee amount with Indian digit grouping: 200000 -> ₹2,00,000."""
    negative = amount < 0
    amount = abs(amount)
    whole = int(round(amount))
    paise = round(amount - int(amount), 2)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    out = f"₹{s}"
    if paise and whole == int(amount):
        out += f".{int(paise * 100):02d}"
    return f"-{out}" if negative else out


def add_working_days(dt: datetime, days: int) -> datetime:
    """Skip Saturdays and Sundays (bank holidays are not modelled in the demo)."""
    while days > 0:
        dt += timedelta(days=1)
        if dt.weekday() < 5:
            days -= 1
    return dt


def step(stage: str, label: str, state: str = "done", detail: str | None = None, ts: str | None = None) -> dict:
    """One entry of a customer-facing tracker (payment or refund). state: done | failed | pending."""
    return {"ts": ts or iso(now()), "stage": stage, "label": label, "state": state, "detail": detail}


def new_rrn(rng: random.Random | None = None) -> str:
    r = rng or random
    return "".join(str(r.randint(0, 9)) for _ in range(12))
