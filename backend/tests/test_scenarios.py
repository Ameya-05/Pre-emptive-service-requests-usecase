"""End-to-end tests: every demo scenario through the real API, event bus and agent pipeline (rule-based reasoning)."""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app, orchestrator, store


@pytest.fixture()
def client():
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def idle(client):
    client.portal.call(orchestrator.idle, 15)


def snap(client):
    return client.get("/api/snapshot").json()


def send(client, amount, payee="P-RAHUL", note="Lunch", session=None, key=None, mpin="1234"):
    return client.post("/api/transfers", json={
        "payee_id": payee, "amount": amount, "note": note, "mode": "IMPS", "mpin": mpin,
        "session_id": session or f"s-{uuid.uuid4().hex[:8]}", "idempotency_key": key or uuid.uuid4().hex})


def fault(client, mode):
    assert client.post("/api/demo/fault", json={"mode": mode}).status_code == 200


def initiate(client, ticket_id, role="staff", by="Ravi (Ops)", status=200):
    r = client.post(f"/api/tickets/{ticket_id}/refund/initiate", json={"role": role, "by": by})
    assert r.status_code == status, r.text
    return r.json()


def only_incident(s):
    assert len(s["incidents"]) == 1, [i["kind"] for i in s["incidents"]]
    return s["incidents"][0]


def test_1_normal_transfer_stays_silent(client):
    start = snap(client)["account"]["balance"]
    r = send(client, 5000)
    assert r.status_code == 200 and r.json()["status"] == "SUCCESS"
    idle(client)
    s = snap(client)
    assert s["incidents"] == [] and s["notifications"] == [] and s["tickets"] == []
    assert s["account"]["balance"] == start - 5000
    assert s["receiver"]["balance"] == 17000
    assert s["activity"][0]["result"] == "Monitored – no issue"


def test_2_double_debit_ticket_then_staff_refund(client):
    start = snap(client)["account"]["balance"]
    fault(client, "double_debit")
    t = send(client, 5000).json()
    assert t["status"] == "SUCCESS"
    idle(client)
    s = snap(client)
    inc = only_incident(s)
    assert inc["kind"] == "DUPLICATE_DEBIT_SUSPECTED" and inc["status"] == "refund_pending"
    assert inc["verdict"]["verdict"] == "DUPLICATE_DEBIT"
    assert inc["verdict"]["recommended_action"] == "RAISE_REFUND_TICKET"
    assert inc["steps"]["escalation"]["status"] == "done"
    # agents never move money: both debits still on the account
    assert s["account"]["balance"] == start - 10000
    assert s["receiver"]["balance"] == 17000
    n = s["notifications"][0]
    assert n["kind"] == "DUPLICATE_REFUND_RAISED" and "3-5 working days" in n["body_en"]
    # ticket raised OPEN for bank staff with full transaction details
    assert len(s["tickets"]) == 1
    tk = s["tickets"][0]
    assert tk["status"] == "OPEN" and tk["requires_human"] and tk["refund_request"] and not tk["refund_ref"]
    assert tk["priority"] == "P1" and "3–5 working days" in tk["sla"]
    tx = tk["transaction"]
    assert len(tx["debits"]) == 2 and tx["total_refunded"] == 0 and tx["excess_debit_outstanding"] == 5000
    assert tx["rrn"] == t["rrn"] and tx["beneficiary"] == "Rahul Sharma" and len(tx["beneficiary_credits"]) == 1
    assert tk["id"] in n["body_en"]
    assert any(e["actor"] == "Notification Agent" for e in tk["timeline"])
    assert s["metrics"]["refund_tickets"] == 1 and s["metrics"]["auto_resolved"] == 0 and s["metrics"]["escalated"] == 0
    assert s["metrics"]["money_restored"] == 0
    assert s["demo"]["fault_mode"] == "normal"  # one-shot fault consumed

    # refund tracker starts at REQUESTED; ≤ ₹50,000 so any staff member may act; customer gets a Track action
    assert tk["refund"]["status"] == "REQUESTED" and tk["approval_level"] == "staff"
    assert n["action"]["type"] == "TRACK_TRANSFER" and n["action"]["payload"]["transfer_id"] == t["id"]
    stages = [x["stage"] for x in s["transfers"][0]["timeline"]]
    assert stages == ["INITIATED", "DEBITED", "DEBITED_AGAIN", "SENT", "CREDITED"]
    assert s["transfers"][0]["refund"]["ticket_id"] == tk["id"]

    # a bank employee initiates the refund from the ticket
    r = initiate(client, tk["id"])
    assert r["refund"]["status"] == "PROCESSING" and r["status"] == "OPEN"
    idle(client)
    s = snap(client)
    assert s["account"]["balance"] == start - 5000
    kinds = [x["kind"] for x in s["notifications"][:2]]
    assert kinds == ["TICKET_RESOLVED", "REFUND_INITIATED"]
    assert s["incidents"][0]["status"] == "resolved" and "bank staff" in s["incidents"][0]["outcome"]
    tk = s["tickets"][0]
    assert tk["status"] == "RESOLVED" and tk["resolved_by"] == "Ravi (Ops)" and tk["refund_ref"]
    assert [x["stage"] for x in tk["refund"]["timeline"]] == ["REQUESTED", "INITIATED", "PROCESSING", "CREDITED"]
    assert all(x["state"] == "done" for x in tk["refund"]["timeline"])
    assert tk["transaction"]["excess_debit_outstanding"] == 0 and tk["transaction"]["total_refunded"] == 5000
    assert s["metrics"]["money_restored"] == 5000 and s["metrics"]["tickets_open"] == 0
    # idempotent: a second click does not refund twice
    initiate(client, tk["id"])
    idle(client)
    assert snap(client)["account"]["balance"] == start - 5000


def test_3_debited_not_credited_ticket_then_staff_refund(client):
    start = snap(client)["account"]["balance"]
    fault(client, "debit_no_credit")
    t = send(client, 5000).json()
    assert t["status"] == "FAILED"
    idle(client)
    s = snap(client)
    inc = only_incident(s)
    assert inc["verdict"]["verdict"] == "DEBITED_NOT_CREDITED" and inc["status"] == "refund_pending"
    assert s["account"]["balance"] == start - 5000  # not refunded by the agents
    assert client.get(f"/api/transfers/{t['id']}").json()["status"] == "FAILED"
    n = s["notifications"][0]
    assert n["kind"] == "FAILED_TXN_REFUND_RAISED" and "3-5 working days" in n["body_en"]
    tk = s["tickets"][0]
    assert tk["status"] == "OPEN" and tk["category"] == "Debited – not credited"
    assert tk["transaction"]["excess_debit_outstanding"] == 5000 and tk["transaction"]["beneficiary_credits"] == []
    assert s["metrics"]["penalty_avoided"] == 0  # nothing refunded yet

    tr = client.get(f"/api/transfers/{t['id']}").json()
    assert [x["stage"] for x in tr["timeline"]] == ["INITIATED", "DEBITED", "SENT", "FAILED"]
    assert tr["timeline"][-1]["state"] == "failed" and tr["refund"]["status"] == "REQUESTED"

    initiate(client, tk["id"])
    idle(client)
    s = snap(client)
    assert s["account"]["balance"] == start
    assert client.get(f"/api/transfers/{t['id']}").json()["status"] == "REVERSED"
    assert s["tickets"][0]["transaction"]["excess_debit_outstanding"] == 0
    assert s["metrics"]["penalty_avoided"] > 0


def _big_failed_refund_ticket(client, amount=60000):
    fault(client, "debit_no_credit")
    t = send(client, amount).json()
    assert t["status"] == "FAILED"
    idle(client)
    tk = snap(client)["tickets"][0]
    assert tk["approval_level"] == "manager" and tk["refund"]["approval_level"] == "manager"
    return t, tk


def test_3b_refund_above_50k_needs_manager(client):
    start = snap(client)["account"]["balance"]
    t, tk = _big_failed_refund_ticket(client)
    assert any("branch manager" in e["event"] for e in tk["timeline"])
    # staff cannot initiate it; nothing moves
    r = initiate(client, tk["id"], status=403)
    assert r["code"] == "MANAGER_APPROVAL_REQUIRED"
    assert snap(client)["tickets"][0]["refund"]["status"] == "REQUESTED"
    # the manager approves -> credited
    initiate(client, tk["id"], role="manager", by="Anita (Branch manager)")
    idle(client)
    s = snap(client)
    assert s["account"]["balance"] == start
    tk = s["tickets"][0]
    assert tk["status"] == "RESOLVED" and tk["refund"]["status"] == "CREDITED"
    assert tk["refund"]["timeline"][1]["label"] == "Refund approved by NovaBank"
    assert "branch manager" in s["incidents"][0]["outcome"]


def test_3c_manager_rejects_refund_with_reason(client):
    start = snap(client)["account"]["balance"]
    t, tk = _big_failed_refund_ticket(client)
    url = f"/api/tickets/{tk['id']}/refund/reject"
    assert client.post(url, json={"role": "staff", "by": "Ravi", "reason": "Not eligible"}).status_code == 403
    assert client.post(url, json={"role": "manager", "by": "Anita", "reason": "   "}).status_code == 422
    r = client.post(url, json={"role": "manager", "by": "Anita (Branch manager)", "reason": "Beneficiary bank confirmed credit"})
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    s = snap(client)
    assert s["account"]["balance"] == start - 60000  # no money moved
    tk = s["tickets"][0]
    assert tk["refund"]["status"] == "REJECTED" and tk["refund"]["rejected_reason"] == "Beneficiary bank confirmed credit"
    assert tk["refund"]["timeline"][-1]["state"] == "failed"
    n = s["notifications"][0]
    assert n["kind"] == "REFUND_REJECTED" and "Beneficiary bank confirmed credit" in n["body_en"] and tk["id"] in n["body_en"]
    assert s["transfers"][0]["refund"]["status"] == "REJECTED"
    assert s["metrics"]["penalty_avoided"] == 0 and s["metrics"]["tickets_open"] == 0
    # a rejected refund can no longer be initiated
    initiate(client, tk["id"], role="manager", by="Anita")
    idle(client)
    assert snap(client)["account"]["balance"] == start - 60000


def test_3d_cannot_reject_after_initiation(client):
    fault(client, "debit_no_credit")
    send(client, 5000)
    idle(client)
    tk = snap(client)["tickets"][0]
    initiate(client, tk["id"])
    idle(client)
    r = client.post(f"/api/tickets/{tk['id']}/refund/reject", json={"role": "manager", "by": "Anita", "reason": "Too late now"})
    assert r.status_code == 409


def test_4a_crash_not_submitted_offers_retry(client):
    fault(client, "crash_not_submitted")
    draft = {"payee_id": "P-RAHUL", "amount": 5000, "note": "Rent share", "mode": "IMPS"}
    client.post("/api/telemetry/crash", json={"session_id": "sess-crash", "screen": "PAYMENT_SUBMIT", "draft": draft})
    idle(client)
    assert snap(client)["incidents"] == []  # one crash is noise
    client.post("/api/telemetry/crash", json={"session_id": "sess-crash", "screen": "PAYMENT_SUBMIT", "draft": draft})
    idle(client)
    s = snap(client)
    inc = only_incident(s)
    assert inc["kind"] == "REPEATED_APP_CRASH" and inc["verdict"]["verdict"] == "TRANSFER_NOT_COMPLETED"
    n = s["notifications"][0]
    assert n["kind"] == "RETRY_OFFER" and n["action"]["type"] == "RETRY_TRANSFER"
    assert n["action"]["payload"]["draft"]["amount"] == 5000
    assert s["demo"]["fault_mode"] == "normal"
    assert s["tickets"] == []
    assert send(client, 5000, note="Rent share").json()["status"] == "SUCCESS"


def test_4b_crash_after_success_confirms_no_retry(client):
    fault(client, "crash_after_success")
    t = send(client, 5000, session="sess-ok").json()
    assert t["status"] == "SUCCESS"
    client.post("/api/telemetry/crash", json={"session_id": "sess-ok", "screen": "PAYMENT_PROCESSING"})
    client.post("/api/telemetry/crash", json={"session_id": "sess-ok", "screen": "TRANSFER_STATUS"})
    idle(client)
    s = snap(client)
    inc = only_incident(s)
    assert inc["verdict"]["verdict"] == "TRANSFER_SUCCEEDED"
    n = s["notifications"][0]
    assert n["kind"] == "TRANSFER_CONFIRMED" and n["action"]["type"] != "RETRY_TRANSFER"
    assert s["tickets"] == []  # no failure, no ticket


def test_5_limit_decline_offer_then_success(client):
    t = send(client, 200000).json()
    assert t["status"] == "DECLINED" and t["decline_code"] == "LIMIT_EXCEEDED"
    assert [x["stage"] for x in t["timeline"]] == ["INITIATED", "DECLINED"] and t["refund"] is None
    idle(client)
    s = snap(client)
    n = s["notifications"][0]
    assert n["kind"] == "LIMIT_OFFER" and n["action"]["payload"]["new_limit"] == 200000
    assert s["tickets"] == []
    assert client.post("/api/account/limit", json={"new_limit": 200000, "mpin": "1234"}).status_code == 200
    assert send(client, 200000).json()["status"] == "SUCCESS"


def test_6_intentional_repeat_is_not_flagged(client):
    send(client, 500, note="Lunch")
    send(client, 500, note="Movie")
    idle(client)
    s = snap(client)
    inc = only_incident(s)
    assert inc["kind"] == "POSSIBLE_DUPLICATE_TRANSFER"
    assert inc["verdict"]["verdict"] == "LEGITIMATE_REPEAT" and inc["status"] == "no_action"
    assert s["notifications"] == [] and s["tickets"] == []
    assert s["metrics"]["false_alarms_prevented"] == 1


def test_7_pending_reassure_then_follow_up(client):
    fault(client, "pending")
    t = send(client, 5000).json()
    assert t["status"] == "PENDING"
    idle(client)
    assert snap(client)["notifications"][0]["kind"] == "PENDING_REASSURE"
    time.sleep(0.6)
    idle(client)
    s = snap(client)
    assert s["notifications"][0]["kind"] == "PENDING_COMPLETED"
    assert s["tickets"] == []
    tl = s["transfers"][0]["timeline"]
    assert [x["stage"] for x in tl] == ["INITIATED", "DEBITED", "SENT", "PROCESSING", "CREDITED"]
    assert all(x["state"] == "done" for x in tl)  # "processing" ticked off once the switch confirmed
    assert s["incidents"][0]["status"] == "resolved"


def test_8_quarter_end_certificates(client):
    client.post("/api/demo/quarter-end")
    s = snap(client)
    assert s["metrics"]["certificates_sent"] == 5
    n = s["notifications"][0]
    assert n["kind"] == "CERTIFICATE_READY" and n["action"]["type"] == "VIEW_CERTIFICATE"
    cert = client.get(f"/api/certificates/{n['action']['payload']['certificate_id']}").json()
    assert cert["customer_name"] == "Priya Sharma" and cert["interest"] > 0


def test_wrong_mpin_and_idempotency(client):
    assert send(client, 100, mpin="0000").status_code == 400
    a = send(client, 100, key="same-key-123").json()
    b = send(client, 100, key="same-key-123").json()
    assert a["id"] == b["id"]
    assert len([t for t in store.transfers.values() if not t.get("seeded")]) == 1


def test_hindi_templates_exist(client):
    fault(client, "double_debit")
    send(client, 5000)
    idle(client)
    n = snap(client)["notifications"][0]
    assert any("ऀ" <= ch <= "ॿ" for ch in n["body_hi"])
