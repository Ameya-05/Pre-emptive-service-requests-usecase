"""⑥ Anticipation Agent – calendar-driven outreach (quarter-end interest certificates)."""
from __future__ import annotations

from datetime import date

from ..store import Store
from ..utils import iso, now

TDS_THRESHOLD = 40000
TDS_THRESHOLD_SENIOR = 50000


def next_quarter_end(today: date) -> tuple[date, str]:
    for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
        q_end = date(today.year, m, d)
        if q_end >= today:
            break
    fy_start = q_end.year if q_end.month > 3 else q_end.year - 1
    q_no = {6: 1, 9: 2, 12: 3, 3: 4}[q_end.month]
    months = {6: "Apr–Jun", 9: "Jul–Sep", 12: "Oct–Dec", 3: "Jan–Mar"}[q_end.month]
    return q_end, f"Q{q_no} FY{fy_start}-{str(fy_start + 1)[-2:]} ({months} {q_end.year})"


def analyse(store: Store) -> dict:
    q_end, label = next_quarter_end(now().date())
    rows = []
    for dep in store.deposits:
        cust = store.customers[dep["customer_id"]]
        annual = dep["principal"] * dep["rate"] / 100
        quarter_interest = round(annual * 92 / 365, 2)
        threshold = TDS_THRESHOLD_SENIOR if cust["senior_citizen"] else TDS_THRESHOLD
        tds = round(quarter_interest * 0.10, 2) if annual > threshold else 0.0
        rows.append({"customer_id": cust["id"], "name": cust["name"], "deposit": dep, "interest": quarter_interest,
                     "tds": tds, "projected_annual_interest": round(annual, 2), "senior": cust["senior_citizen"]})
    tds_count = sum(1 for r in rows if r["tds"] > 0)
    return {"quarter_end": q_end.isoformat(), "quarter": label, "customers": rows,
            "insight": f"{len(rows)} customers hold interest-bearing deposits; {tds_count} crossed the TDS threshold "
                       f"(₹40,000, ₹50,000 for seniors) and will see TDS – certificates include Form 16A guidance so they "
                       f"don't need to call the branch at tax-filing time."}


def generate_certificate(store: Store, row: dict, quarter: str) -> dict:
    cert = {"id": store.next_id("CERT", 1), "customer_id": row["customer_id"], "customer_name": row["name"],
            "pan": store.customers[row["customer_id"]]["pan"], "quarter": quarter, "deposit_id": row["deposit"]["id"],
            "deposit_type": row["deposit"]["type"], "principal": row["deposit"]["principal"], "rate": row["deposit"]["rate"],
            "interest": row["interest"], "tds": row["tds"], "net_interest": round(row["interest"] - row["tds"], 2),
            "generated_at": iso(now()), "bank": "NovaBank", "branch": "Koramangala, Bengaluru"}
    store.certificates[cert["id"]] = cert
    return cert
