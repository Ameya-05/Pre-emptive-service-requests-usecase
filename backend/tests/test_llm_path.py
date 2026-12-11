"""Exercises the Groq tool-calling code path with a fake client (no network), plus guardrails."""
import asyncio
import json
from types import SimpleNamespace as NS

from app.agents import notification, reasoning
from app.llm import llm
from app.store import Store
from app.transfer_engine import _credit_beneficiary


def _tool_call(cid, name, args):
    return NS(id=cid, type="function", function=NS(name=name, arguments=json.dumps(args)))


class FakeCompletions:
    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.requests = []

    async def create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs.get("messages", []))})
        msg = self.scripted.pop(0)
        if isinstance(msg, Exception):
            raise msg
        return NS(choices=[NS(message=msg)], usage=NS(total_tokens=100))


class ToolGlitch(Exception):
    status_code = 400

    def __init__(self):
        super().__init__("Error code: 400 - Tool call validation failed: attempted to call tool 'json' which was not in request.tools")


def _with_fake(scripted):
    fake = FakeCompletions(scripted)
    llm.client = NS(chat=NS(completions=fake))
    return fake


def _dup_store():
    s = Store()
    t = {"id": "TXN-9", "customer_id": "C001", "from_account": "A-PRIYA", "payee_id": "P-RAHUL", "amount": 5000.0,
         "note": "x", "mode": "IMPS", "rrn": "123456789012", "status": "SUCCESS", "session_id": "s1",
         "created_at": "2026-11-13T10:00:00+00:00", "updated_at": "", "fault": "double_debit", "mpin_verified": True,
         "seeded": False, "decline_code": None, "failure_reason": None, "beneficiary_credited": False, "channel": "mobile_app"}
    s.transfers["TXN-9"] = t
    s.post_ledger("A-PRIYA", "DEBIT", 5000, "Transfer", rrn=t["rrn"], transfer_id="TXN-9")
    s.post_ledger("A-PRIYA", "DEBIT", 5000, "Transfer", rrn=t["rrn"], transfer_id="TXN-9")
    _credit_beneficiary(s, t)
    return s


def test_groq_tool_loop_produces_verdict():
    store = _dup_store()
    fake = _with_fake([
        NS(content="", tool_calls=[_tool_call("c1", "get_ledger_for_transfer", {"transfer_id": "TXN-9"})]),
        NS(content="", tool_calls=[_tool_call("c2", "submit_verdict", {
            "verdict": "DUPLICATE_DEBIT", "confidence": 0.96, "recommended_action": "RAISE_REFUND_TICKET",
            "reasoning": "Two debits share one RRN.", "evidence": ["2 debits same RRN"],
            "customer_facing_cause": "a technical glitch"})]),
    ])
    try:
        v = asyncio.run(reasoning.reason(store, {"type": "DUPLICATE_DEBIT_SUSPECTED", "title": "t", "customer_id": "C001",
                                                  "transfer_id": "TXN-9", "session_id": "s1", "rule": "r", "facts": {}}))
    finally:
        llm.client = None
    assert v["engine"] == "groq" and v["verdict"] == "DUPLICATE_DEBIT"
    assert v["tool_calls"][0]["tool"] == "get_ledger_for_transfer"
    assert '"debits_sharing_same_rrn": 2' in v["tool_calls"][0]["result"]
    # the tool result was fed back to the model
    assert fake.requests[1]["messages"][-1]["role"] == "tool"


def test_invalid_model_output_falls_back_to_rules():
    store = _dup_store()
    _with_fake([NS(content="", tool_calls=[_tool_call("c1", "submit_verdict", {"verdict": "MADE_UP", "recommended_action": "X"})])])
    try:
        v = asyncio.run(reasoning.reason(store, {"type": "DUPLICATE_DEBIT_SUSPECTED", "title": "t", "customer_id": "C001",
                                                  "transfer_id": "TXN-9", "session_id": "s1", "rule": "r", "facts": {}}))
    finally:
        llm.client = None
    assert v["engine"] == "rules" and v["verdict"] == "DUPLICATE_DEBIT" and "invalid verdict" in v["fallback_reason"]


def test_tool_glitch_falls_back_to_evidence_mode_with_ai():
    store = _dup_store()
    verdict = {"verdict": "DUPLICATE_DEBIT", "confidence": 0.95, "recommended_action": "RAISE_REFUND_TICKET",
               "reasoning": "Two debits with one RRN, one credit.", "evidence": ["2 debits"], "customer_facing_cause": "glitch",
               "suggested_daily_limit": None}
    fake = _with_fake([ToolGlitch(), ToolGlitch(), NS(content=json.dumps(verdict), tool_calls=None)])
    try:
        v = asyncio.run(reasoning.reason(store, {"type": "DUPLICATE_DEBIT_SUSPECTED", "title": "t", "customer_id": "C001",
                                                  "transfer_id": "TXN-9", "session_id": "s1", "rule": "r", "facts": {}}))
    finally:
        llm.client = None
    assert v["engine"] == "groq" and v["mode"] == "evidence" and v["verdict"] == "DUPLICATE_DEBIT"
    assert [t["tool"] for t in v["tool_calls"]] == ["get_transfer", "get_ledger_for_transfer", "get_beneficiary_credit_status"]
    assert "Evidence:" in fake.requests[-1]["messages"][-1]["content"]


def test_notification_guardrail_rejects_links_and_credential_requests():
    store = Store()
    bad = {"title_en": "Alert", "body_en": "Hi Priya, click https://x.co and share your OTP to get ₹5,000 back",
           "title_hi": "अलर्ट", "body_hi": "नमस्ते प्रिया ₹5,000"}
    _with_fake([NS(content=json.dumps(bad, ensure_ascii=False), tool_calls=None)])
    try:
        msg = asyncio.run(notification.compose(store, "C001", "DUPLICATE_REFUND_RAISED", {"amount": 5000, "payee": "Rahul Sharma"}))
    finally:
        llm.client = None
    assert msg["engine"] == "template" and "guardrail" in msg["guard_note"]
    assert "https" not in msg["body_en"] and "₹5,000" in msg["body_en"]


def test_notification_accepts_good_ai_draft():
    store = Store()
    good = {"title_en": "Refund on the way", "body_en": "Hi Priya, your ₹5,000 transfer to Rahul was debited twice – the extra ₹5,000 will be refunded within 3-5 working days.",
            "title_hi": "रिफंड प्रक्रिया में", "body_hi": "नमस्ते प्रिया, ₹5,000 दो बार कटे थे – अतिरिक्त राशि 3-5 कार्य दिवसों में वापस आएगी।"}
    _with_fake([NS(content=json.dumps(good, ensure_ascii=False), tool_calls=None)])
    try:
        msg = asyncio.run(notification.compose(store, "C001", "DUPLICATE_REFUND_RAISED", {"amount": 5000, "payee": "Rahul Sharma"}))
    finally:
        llm.client = None
    assert msg["engine"] == "groq" and msg["body_en"] == good["body_en"]


def test_notification_rejects_ai_draft_claiming_instant_refund():
    store = Store()
    bad = {"title_en": "Refunded", "body_en": "Hi Priya, your ₹5,000 transfer was debited twice – we've already refunded the extra ₹5,000.",
           "title_hi": "वापस", "body_hi": "नमस्ते प्रिया, अतिरिक्त ₹5,000 वापस कर दिए गए हैं।"}
    _with_fake([NS(content=json.dumps(bad, ensure_ascii=False), tool_calls=None)])
    try:
        msg = asyncio.run(notification.compose(store, "C001", "DUPLICATE_REFUND_RAISED", {"amount": 5000, "payee": "Rahul Sharma"}))
    finally:
        llm.client = None
    assert msg["engine"] == "template" and "3-5 working days" in msg["guard_note"]
    assert "3-5 working days" in msg["body_en"]
