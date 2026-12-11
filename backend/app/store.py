"""In-memory demo data store (core banking + app telemetry + ops), reseeded on every reset.

lean-ctx: in-memory store is enough for a single-presenter demo; move to a real DB when multiple
users or persistence across restarts are needed.
"""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import timedelta

from .config import PRIMARY_ACCOUNT, PRIMARY_CUSTOMER
from .utils import iso, new_rrn, now, parse


FAULT_MODES = {
    "normal": "Normal – transfer succeeds",
    "double_debit": "Double debit – switch retry debits the customer twice",
    "debit_no_credit": "Debited, not credited – beneficiary bank times out",
    "crash_not_submitted": "App crash ×2 – transfer never submitted",
    "crash_after_success": "App crash ×2 – transfer actually succeeded",
    "pending": "Pending – stuck at the payment switch",
}
ONE_SHOT_TRANSFER_FAULTS = {"double_debit", "debit_no_credit", "pending"}
CRASH_FAULTS = {"crash_not_submitted", "crash_after_success"}


class Store:
    def __init__(self) -> None:
        self.generation = 0
        self.reset()

    # ------------------------------------------------------------------ ids
    def next_id(self, prefix: str, start: int = 1) -> str:
        self._counters[prefix] += 1
        return f"{prefix}-{start + self._counters[prefix] - 1:04d}"

    # ---------------------------------------------------------------- reset
    def reset(self) -> None:
        self.generation += 1
        self._counters: dict[str, int] = defaultdict(int)
        self.customers: dict[str, dict] = {}
        self.accounts: dict[str, dict] = {}
        self.payees: dict[str, dict] = {}
        self.transfers: dict[str, dict] = {}
        self.ledger: list[dict] = []
        self.mandates: list[dict] = []
        self.crashes: list[dict] = []
        self.tickets: dict[str, dict] = {}
        self.notifications: list[dict] = []
        self.incidents: dict[str, dict] = {}
        self.certificates: dict[str, dict] = {}
        self.deposits: list[dict] = []
        self.reversals: dict[str, dict] = {}
        self.activity: list[dict] = []
        self.idempotency: dict[str, str] = {}
        self.fault_mode = "normal"
        self.language = "en"
        _seed(self)

    # -------------------------------------------------------------- helpers
    def post_ledger(self, account_id: str, entry_type: str, amount: float, description: str,
                    *, rrn: str | None = None, transfer_id: str | None = None,
                    category: str = "transfer", ts=None) -> dict:
        acct = self.accounts[account_id]
        acct["balance"] = round(acct["balance"] + (amount if entry_type == "CREDIT" else -amount), 2)
        entry = {
            "id": self.next_id("LED"),
            "account_id": account_id,
            "ts": iso(ts or now()),
            "type": entry_type,
            "amount": amount,
            "balance_after": acct["balance"],
            "description": description,
            "rrn": rrn,
            "transfer_id": transfer_id,
            "category": category,
        }
        self.ledger.append(entry)
        return entry

    def ledger_for(self, account_id: str, limit: int | None = None) -> list[dict]:
        rows = [e for e in self.ledger if e["account_id"] == account_id]
        rows.sort(key=lambda e: e["ts"], reverse=True)
        return rows[:limit] if limit else rows

    def used_today(self, account_id: str) -> float:
        today = now().date()
        return sum(
            t["amount"] for t in self.transfers.values()
            if t["from_account"] == account_id and t["status"] in {"SUCCESS", "PENDING"}
            and parse(t["created_at"]).date() == today and not t.get("seeded")
        )

    def add_activity(self, event_type: str, summary: str, result: str, flagged: bool) -> None:
        self.activity.insert(0, {"ts": iso(now()), "event": event_type, "summary": summary,
                                 "result": result, "flagged": flagged})
        del self.activity[40:]


# ====================================================================== seed
def _seed(s: Store) -> None:
    rng = random.Random(42)
    t0 = now()

    s.customers = {
        "C001": {"id": "C001", "name": "Priya Sharma", "phone": "+91 98XXX X4521", "language": "en",
                 "pan": "XXXXX1234K", "segment": "Salaried", "senior_citizen": False},
        "C003": {"id": "C003", "name": "Anil Mehta", "phone": "+91 99XXX X1180", "language": "en",
                 "pan": "XXXXX8812L", "segment": "Business", "senior_citizen": False},
        "C004": {"id": "C004", "name": "Meera Iyer", "phone": "+91 97XXX X3307", "language": "en",
                 "pan": "XXXXX4471M", "segment": "Salaried", "senior_citizen": False},
        "C005": {"id": "C005", "name": "Joseph D'Souza", "phone": "+91 98XXX X9921", "language": "en",
                 "pan": "XXXXX2209J", "segment": "Retired", "senior_citizen": True},
        "C006": {"id": "C006", "name": "Vikram Rao", "phone": "+91 90XXX X6650", "language": "hi",
                 "pan": "XXXXX7733V", "segment": "HNI", "senior_citizen": False},
    }
    s.accounts = {
        PRIMARY_ACCOUNT: {"id": PRIMARY_ACCOUNT, "customer_id": PRIMARY_CUSTOMER, "bank": "NovaBank",
                          "holder": "Priya Sharma", "number_masked": "XXXX 1234", "type": "Savings",
                          "balance": 0.0, "daily_limit": 100000.0, "ifsc": "NOVA0000812"},
        "A-MOM": {"id": "A-MOM", "customer_id": None, "bank": "NovaBank", "holder": "Sunita Sharma",
                  "number_masked": "XXXX 4410", "type": "Savings", "balance": 64000.0, "daily_limit": 100000.0},
        "EXT-RAHUL": {"id": "EXT-RAHUL", "customer_id": None, "bank": "Bharat Bank", "holder": "Rahul Sharma",
                      "number_masked": "XXXX 7781", "type": "Savings", "balance": 12000.0, "daily_limit": 0},
        "EXT-LANDLORD": {"id": "EXT-LANDLORD", "customer_id": None, "bank": "Metro Bank",
                         "holder": "R.K. Properties", "number_masked": "XXXX 9032", "type": "Current",
                         "balance": 250000.0, "daily_limit": 0},
    }
    s.payees = {
        "P-RAHUL": {"id": "P-RAHUL", "name": "Rahul Sharma", "relation": "Brother", "bank": "Bharat Bank",
                    "account_masked": "XXXX 7781", "ifsc": "BHRT0001234", "upi": "rahul.s@bharat",
                    "account_id": "EXT-RAHUL", "initials": "RS"},
        "P-MOM": {"id": "P-MOM", "name": "Sunita Sharma", "relation": "Mom", "bank": "NovaBank",
                  "account_masked": "XXXX 4410", "ifsc": "NOVA0000812", "upi": "sunita@nova",
                  "account_id": "A-MOM", "initials": "SS"},
        "P-LANDLORD": {"id": "P-LANDLORD", "name": "R.K. Properties", "relation": "Landlord", "bank": "Metro Bank",
                       "account_masked": "XXXX 9032", "ifsc": "MTRO0004410", "upi": "rkprop@metro",
                       "account_id": "EXT-LANDLORD", "initials": "RK"},
    }
    s.mandates = [
        {"id": "M-1023", "customer_id": PRIMARY_CUSTOMER, "type": "UPI AutoPay (SIP)",
         "beneficiary": "Nova Mutual Fund", "payee_id": None, "amount": 5000.0, "frequency": "Monthly",
         "day_of_month": 5, "status": "ACTIVE"},
        {"id": "M-1007", "customer_id": PRIMARY_CUSTOMER, "type": "Standing Instruction (Rent)",
         "beneficiary": "R.K. Properties", "payee_id": "P-LANDLORD", "amount": 18000.0, "frequency": "Monthly",
         "day_of_month": 1, "status": "ACTIVE"},
    ]

    # ---- six months of history for Priya (builds the "behavioural pattern")
    events: list[tuple] = []  # (ts, type, amount, description, category, payee_id, note)
    merchants = [("BigBasket – groceries", 600, 2800), ("Swiggy", 250, 900), ("Electricity bill – BESCOM", 1200, 2600),
                 ("Airtel postpaid", 599, 999), ("Amazon Pay", 400, 4500), ("Metro card recharge", 200, 500)]
    rahul_notes = ["Lunch", "Movie", "Cab share", "Groceries", "Birthday gift", "Dinner", "Petrol"]
    ist = timedelta(hours=5, minutes=30)  # clock hours below are Indian local time; timestamps stored in UTC
    for days_ago in range(180, 1, -1):
        day = t0 - timedelta(days=days_ago)
        base = day.replace(hour=10, minute=0, second=0, microsecond=0)
        if day.day == 1:
            events.append((base.replace(hour=9), "CREDIT", 95000.0, "Salary – Acme Infotech Pvt Ltd", "salary", None, None))
            events.append((base.replace(hour=11), "DEBIT", 18000.0, "Rent SI – R.K. Properties", "mandate", "P-LANDLORD", "Rent"))
        if day.day == 5:
            events.append((base, "DEBIT", 5000.0, "UPI AutoPay – Nova Mutual Fund SIP", "mandate", None, None))
        if day.day == 10:
            events.append((base.replace(hour=19), "DEBIT", 10000.0, "Transfer to Sunita Sharma", "transfer", "P-MOM", "Monthly support"))
        if rng.random() < 0.09:
            n = 2 if rng.random() < 0.35 else 1  # Priya often sends Rahul money twice in a day
            for k in range(n):
                amt = float(rng.choice([500, 500, 750, 1000, 1500, 2000]))
                events.append((base.replace(hour=13 + k * 3, minute=rng.randint(0, 59)), "DEBIT", amt,
                               "Transfer to Rahul Sharma", "transfer", "P-RAHUL", rng.choice(rahul_notes)))
        if rng.random() < 0.3:
            name, lo, hi = rng.choice(merchants)
            events.append((base.replace(hour=rng.randint(8, 21), minute=rng.randint(0, 59)), "DEBIT",
                           float(rng.randint(lo, hi)), f"UPI – {name}", "merchant", None, None))
    events = [(ts - ist, *rest) for ts, *rest in events]
    events.sort(key=lambda e: e[0])

    final_balance = 285000.0
    net = sum(a if typ == "CREDIT" else -a for _, typ, a, *_ in events)
    acct = s.accounts[PRIMARY_ACCOUNT]
    acct["balance"] = round(final_balance - net, 2)
    s.ledger.append({"id": s.next_id("LED"), "account_id": PRIMARY_ACCOUNT, "ts": iso(t0 - timedelta(days=181)),
                     "type": "CREDIT", "amount": acct["balance"], "balance_after": acct["balance"],
                     "description": "Opening balance", "rrn": None, "transfer_id": None, "category": "opening"})
    for ts, typ, amount, desc, cat, payee_id, note in events:
        rrn = new_rrn(rng)
        transfer_id = None
        if cat == "transfer" or (cat == "mandate" and payee_id):
            transfer_id = s.next_id("TXN", 100)
            s.transfers[transfer_id] = {
                "id": transfer_id, "customer_id": PRIMARY_CUSTOMER, "from_account": PRIMARY_ACCOUNT,
                "payee_id": payee_id, "amount": amount, "note": note, "mode": "IMPS", "rrn": rrn,
                "status": "SUCCESS", "session_id": f"hist-{transfer_id}", "created_at": iso(ts),
                "updated_at": iso(ts), "fault": "normal", "mpin_verified": True, "seeded": True,
                "decline_code": None, "failure_reason": None, "beneficiary_credited": True,
                "channel": "mandate" if cat == "mandate" else "mobile_app",
            }
        s.post_ledger(PRIMARY_ACCOUNT, typ, amount, desc, rrn=rrn, transfer_id=transfer_id, category=cat, ts=ts)
    s.ledger.sort(key=lambda e: e["ts"])

    # ---- deposits for quarter-end interest-certificate outreach
    start = t0 - timedelta(days=400)
    s.deposits = [
        {"id": "FD-55012", "customer_id": "C001", "type": "Fixed Deposit", "principal": 200000.0, "rate": 7.10, "opened": iso(start)},
        {"id": "FD-55120", "customer_id": "C003", "type": "Fixed Deposit", "principal": 500000.0, "rate": 7.25, "opened": iso(start)},
        {"id": "RD-33019", "customer_id": "C004", "type": "Recurring Deposit", "principal": 350000.0, "rate": 7.00, "opened": iso(start)},
        {"id": "FD-55301", "customer_id": "C005", "type": "Senior Citizen FD", "principal": 800000.0, "rate": 7.60, "opened": iso(start)},
        {"id": "FD-55488", "customer_id": "C006", "type": "Fixed Deposit", "principal": 1000000.0, "rate": 7.25, "opened": iso(start)},
    ]
