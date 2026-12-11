"""④ Notification Agent – writes the proactive SMS/push (EN + HI) with Groq, guarded by content rules and templates."""
from __future__ import annotations

import json
import re
import time

from ..llm import LLMError, llm
from ..store import Store
from ..utils import inr, iso, now

INTENTS = {
    "DUPLICATE_REFUND_RAISED": "Tell the customer we detected a duplicate debit for one transfer and have raised a refund request; the extra amount will be refunded to their account within 3-5 working days. Give the reference; no action needed. Do NOT say it is already refunded.",
    "FAILED_TXN_REFUND_RAISED": "Tell the customer the transfer failed at the receiver's bank and we have raised a refund request; the debited amount will be refunded to their account within 3-5 working days. Give the reference. Do NOT say it is already refunded.",
    "RECALL_REFUND_RAISED": "Tell the customer the same payment reached the receiver twice and we have raised a case to recover it; the extra amount will be refunded within 3-5 working days. Give the reference. Do NOT say it is already refunded.",
    "UNDER_REVIEW": "Tell the customer we noticed something unusual with their recent transfer and a specialist is reviewing it; give the reference.",
    "RETRY_OFFER": "Tell the customer the app closed unexpectedly before their transfer was sent, no money left their account, and they can retry with one tap (details saved).",
    "TRANSFER_CONFIRMED": "Reassure the customer that although the app closed, their transfer WAS successful and the receiver got the money – they should NOT send it again.",
    "PENDING_REASSURE": "Tell the customer the transfer is being processed by the payment network, the money is safe, they should not retry, and we will confirm automatically.",
    "PENDING_COMPLETED": "Confirm the earlier pending transfer has now completed successfully.",
    "LIMIT_OFFER": "Tell the customer the transfer was declined only because it is above their daily limit, and offer to raise the limit instantly (they confirm with MPIN inside the app) and complete the transfer.",
    "INSUFFICIENT_FUNDS": "Tell the customer the transfer was declined because the available balance is lower than the amount; state the available balance.",
    "CERTIFICATE_READY": "Tell the customer their interest certificate for the quarter is ready in the app, with interest earned and TDS (if any) – useful for tax filing.",
    "TICKET_RESOLVED": "Tell the customer their case is resolved: the bank has refunded the amount and it has been credited back to their account.",
    "REFUND_INITIATED": "Tell the customer the bank has started their refund and it is being processed; they can track it in the app.",
    "REFUND_REJECTED": "Tell the customer the refund request could not be approved, give the reason, and that they can contact the branch.",
}
REFUND_PROMISE = {"DUPLICATE_REFUND_RAISED", "FAILED_TXN_REFUND_RAISED", "RECALL_REFUND_RAISED"}

SYSTEM = """You write proactive notifications for NovaBank (Indian retail bank) customers, shown as push/SMS.
Rules:
- Each body max 2 short sentences, under 200 characters. Warm, specific, calm.
- Say what happened and what the bank already did. Use the customer's first name.
- Use amounts exactly as given (₹ with Indian digit grouping). Never invent numbers, dates or references.
- NEVER include links/URLs, NEVER ask for OTP, PIN, MPIN, password or card details. Never blame the customer. No internal codes.
- If a ticket_id is given, include it exactly as "Ref <ticket_id>" so the customer can track it.
- Hindi version: natural conversational Hindi in Devanagari, same facts and amounts.
Return JSON: {"title_en": "...", "body_en": "...", "title_hi": "...", "body_hi": "..."}"""

_BAD = re.compile(r"https?://|www\.|\.com\b|\b(share|send|tell|provide|enter)\b[^.]{0,30}\b(otp|pin|mpin|password|cvv)\b", re.I)


def _fmt(facts: dict) -> dict:
    out = dict(facts)
    for k in ("amount", "balance", "new_limit", "current_limit", "interest", "tds"):
        if isinstance(out.get(k), (int, float)):
            out[k + "_text"] = inr(out[k])
    return out


def template(kind: str, f: dict, first: str) -> dict:
    a, p = f.get("amount_text", ""), f.get("payee", "the receiver")
    tid = f.get("ticket_id")
    ref_en, ref_hi = (f" Ref {tid}.", f" रेफ {tid}।") if tid else ("", "")
    T = {
        "DUPLICATE_REFUND_RAISED": ("Duplicate debit – refund on the way", f"Hi {first}, your {a} transfer to {p} was debited twice. The extra {a} will be refunded to your account within 3-5 working days.{ref_en}",
                                    "डुप्लिकेट डेबिट – रिफंड प्रक्रिया में", f"नमस्ते {first}, {p} को {a} का ट्रांसफर दो बार कटा था। अतिरिक्त {a} 3-5 कार्य दिवसों में आपके खाते में वापस आ जाएंगे।{ref_hi}"),
        "FAILED_TXN_REFUND_RAISED": ("Transfer failed – refund on the way", f"Hi {first}, your {a} transfer to {p} failed at {f.get('payee_bank', 'their bank')}. {a} will be refunded to your account within 3-5 working days.{ref_en}",
                                     "ट्रांसफर विफल – रिफंड प्रक्रिया में", f"नमस्ते {first}, {p} को {a} का ट्रांसफर {f.get('payee_bank', 'उनके बैंक')} पर विफल हुआ। {a} 3-5 कार्य दिवसों में आपके खाते में वापस आ जाएंगे।{ref_hi}"),
        "RECALL_REFUND_RAISED": ("Duplicate payment – refund on the way", f"Hi {first}, your {a} payment reached {p} twice. We've raised a case and the extra {a} will be refunded within 3-5 working days.{ref_en}",
                                 "डुप्लिकेट भुगतान – रिफंड प्रक्रिया में", f"नमस्ते {first}, {p} को आपका {a} का भुगतान दो बार पहुँचा। अतिरिक्त {a} 3-5 कार्य दिवसों में वापस आ जाएंगे।{ref_hi}"),
        "UNDER_REVIEW": ("We're checking a transaction", f"Hi {first}, we noticed something unusual with a recent transfer. A specialist is reviewing it (Ref {f.get('ticket_id', '')}).",
                         "लेन-देन की जाँच", f"नमस्ते {first}, हाल के एक ट्रांसफर में कुछ असामान्य दिखा। विशेषज्ञ इसकी जाँच कर रहे हैं (रेफ {f.get('ticket_id', '')})।"),
        "RETRY_OFFER": ("Your transfer didn't go through", f"Hi {first}, the app closed before your {a} transfer to {p} was sent – no money left your account. Retry in one tap?",
                        "आपका ट्रांसफर नहीं हुआ", f"नमस्ते {first}, {p} को {a} भेजने से पहले ऐप बंद हो गया – आपके खाते से पैसे नहीं कटे। एक टैप में दोबारा भेजें?"),
        "TRANSFER_CONFIRMED": ("Your transfer was successful ✓", f"Hi {first}, the app closed, but your {a} transfer to {p} was successful. No need to send it again.",
                               "ट्रांसफर सफल रहा ✓", f"नमस्ते {first}, ऐप बंद हो गया था, लेकिन {p} को {a} का ट्रांसफर सफल रहा। दोबारा भेजने की ज़रूरत नहीं है।"),
        "PENDING_REASSURE": ("Transfer processing – please don't retry", f"Hi {first}, your {a} transfer to {p} is being processed by the payment network. Your money is safe; we'll confirm shortly.",
                             "ट्रांसफर प्रोसेस हो रहा है", f"नमस्ते {first}, {p} को {a} का ट्रांसफर प्रोसेस हो रहा है। आपका पैसा सुरक्षित है, दोबारा न भेजें – हम जल्द पुष्टि करेंगे।"),
        "PENDING_COMPLETED": ("Transfer completed ✓", f"Hi {first}, your {a} transfer to {p} has now completed successfully.",
                              "ट्रांसफर पूरा हुआ ✓", f"नमस्ते {first}, {p} को आपका {a} का ट्रांसफर अब सफलतापूर्वक पूरा हो गया है।"),
        "LIMIT_OFFER": ("Raise your limit to complete this transfer", f"Hi {first}, your {a} transfer was declined as it's above your {f.get('current_limit_text', '')} daily limit. Raise it to {f.get('new_limit_text', '')} instantly?",
                        "सीमा बढ़ाकर ट्रांसफर पूरा करें", f"नमस्ते {first}, {a} का ट्रांसफर आपकी {f.get('current_limit_text', '')} की दैनिक सीमा से अधिक था। सीमा तुरंत {f.get('new_limit_text', '')} करें?"),
        "INSUFFICIENT_FUNDS": ("Transfer declined – low balance", f"Hi {first}, your {a} transfer was declined because your available balance is {f.get('balance_text', '')}.",
                               "कम बैलेंस से ट्रांसफर अस्वीकृत", f"नमस्ते {first}, आपका {a} का ट्रांसफर अस्वीकृत हुआ क्योंकि उपलब्ध बैलेंस {f.get('balance_text', '')} है।"),
        "CERTIFICATE_READY": ("Your interest certificate is ready", f"Hi {first}, your {f.get('quarter', '')} interest certificate is ready in the app: interest {f.get('interest_text', '')}, TDS {f.get('tds_text', '₹0')}.",
                              "ब्याज प्रमाणपत्र तैयार है", f"नमस्ते {first}, {f.get('quarter', '')} का ब्याज प्रमाणपत्र ऐप में तैयार है: ब्याज {f.get('interest_text', '')}, TDS {f.get('tds_text', '₹0')}।"),
        "TICKET_RESOLVED": ("Refund credited ✓", f"Hi {first}, your case {f.get('ticket_id', '')} is resolved. {a} has been refunded to your account.",
                            "रिफंड जमा ✓", f"नमस्ते {first}, आपका केस {f.get('ticket_id', '')} हल हो गया है। {a} आपके खाते में वापस जमा कर दिए गए हैं।"),
        "REFUND_INITIATED": ("Refund started", f"Hi {first}, NovaBank has started your refund of {a}. It is being processed – track it in the app.{ref_en}",
                             "रिफंड शुरू हुआ", f"नमस्ते {first}, NovaBank ने आपका {a} का रिफंड शुरू कर दिया है। ऐप में इसकी स्थिति देखें।{ref_hi}"),
        "REFUND_REJECTED": ("Refund request not approved", f"Hi {first}, your refund request for {a} was not approved: {f.get('reason', '')}. Please contact your branch.{ref_en}",
                            "रिफंड अनुरोध स्वीकृत नहीं", f"नमस्ते {first}, आपका {a} का रिफंड अनुरोध स्वीकृत नहीं हुआ: {f.get('reason', '')}। कृपया अपनी शाखा से संपर्क करें।{ref_hi}"),
    }
    title_en, body_en, title_hi, body_hi = T[kind]
    return {"title_en": title_en, "body_en": body_en, "title_hi": title_hi, "body_hi": body_hi}


def _valid(msg: dict, facts: dict, kind: str = "") -> str | None:
    for k in ("title_en", "body_en", "title_hi", "body_hi"):
        if not isinstance(msg.get(k), str) or not msg[k].strip():
            return f"missing {k}"
    if any(_BAD.search(msg[k]) for k in ("body_en", "body_hi", "title_en")):
        return "contains link or credential request"
    if len(msg["body_en"]) > 280 or len(msg["body_hi"]) > 320:
        return "too long"
    if not re.search(r"[ऀ-ॿ]", msg["body_hi"]):
        return "Hindi text not in Devanagari"
    if facts.get("ticket_id") and facts["ticket_id"] not in msg["body_en"]:
        return "ticket reference missing"
    if kind in REFUND_PROMISE and not re.search(r"3\s*[-–to]+\s*5 working days", msg["body_en"], re.I):
        return "refund timeline (3-5 working days) missing"
    amt = facts.get("amount")
    if isinstance(amt, (int, float)):
        digits = re.sub(r"\D", "", msg["body_en"])
        if str(int(amt)) not in digits:
            return "amount missing from message"
    return None


async def compose(store: Store, customer_id: str, kind: str, facts: dict, *, use_llm: bool = True) -> dict:
    cust = store.customers[customer_id]
    first = cust["name"].split()[0]
    f = _fmt(facts)
    started = time.perf_counter()
    engine, guard_note = "template", None
    msg = None
    if use_llm and llm.available:
        shown = {k: v for k, v in f.items() if k not in {"transfer_id", "rrn", "reversal_ref"}}
        user = (f"Notification type: {kind}\nIntent: {INTENTS[kind]}\nCustomer first name: {first}\n"
                f"Facts: {json.dumps(shown, ensure_ascii=False, default=str)}")
        try:
            candidate = await llm.json_completion(SYSTEM, user, temperature=0.4, max_tokens=1500)
            problem = _valid(candidate, facts, kind)
            if problem:
                guard_note = f"AI draft rejected by guardrail ({problem}) – used approved template"
            else:
                msg, engine = candidate, "groq"
        except LLMError as exc:
            guard_note = f"Groq unavailable ({exc}) – used approved template"
    if msg is None:
        msg = template(kind, f, first)
    return {**{k: msg[k].strip() for k in ("title_en", "body_en", "title_hi", "body_hi")}, "engine": engine,
            "guard_note": guard_note, "latency_ms": int((time.perf_counter() - started) * 1000)}


def deliver(store: Store, customer_id: str, kind: str, msg: dict, *, action: dict | None = None,
            incident_id: str | None = None) -> dict:
    n = {"id": store.next_id("NTF", 1), "customer_id": customer_id, "kind": kind, "ts": iso(now()),
         "title_en": msg["title_en"], "body_en": msg["body_en"], "title_hi": msg["title_hi"], "body_hi": msg["body_hi"],
         "channels": ["Push", "SMS"], "action": action, "incident_id": incident_id, "read": False, "engine": msg["engine"]}
    store.notifications.insert(0, n)
    return n
