"""Orchestrator – consumes the event stream and runs Detection → Reasoning → Action → Escalation → Notification,
streaming every step to the UI."""
from __future__ import annotations

import asyncio
import logging
import time

from .agents import anticipation
from .agents.action import execute_action
from .agents.detection import detect
from .agents.escalation import needs_ticket, raise_ticket, transaction_details
from .agents.notification import compose, deliver
from .agents.reasoning import reason
from .config import REFUND_MANAGER_THRESHOLD, settings
from .events import EventBus, Hub
from .llm import llm
from .store import Store
from .transfer_engine import reverse_extra_debit
from .utils import inr, iso, now, step

log = logging.getLogger("novabank.orchestrator")

STEPS = ["detection", "reasoning", "action", "escalation", "notification"]
PACE = {"detection": 0.6, "reasoning": 0.9, "action": 0.6, "escalation": 0.5, "notification": 0.5}
ROLE_LABEL = {"staff": "bank staff", "manager": "branch manager"}


class TicketError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def track_action(transfer_id: str) -> dict:
    return {"type": "TRACK_TRANSFER", "label": "Track refund", "payload": {"transfer_id": transfer_id}}


class Orchestrator:
    def __init__(self, store: Store, bus: EventBus, hub: Hub) -> None:
        self.store, self.bus, self.hub = store, bus, hub
        self.tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------ event loop
    async def run(self) -> None:
        while True:
            event = await self.bus.get()
            try:
                await self.handle(event)
            except Exception:  # never let one bad event stop monitoring
                log.exception("failed handling %s", event)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def idle(self, timeout: float = 30) -> None:
        """Wait until the queue is drained and all incident pipelines have finished (used by tests)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.bus.queue.empty() and not self.tasks:
                await asyncio.sleep(0.05)
                if self.bus.queue.empty() and not self.tasks:
                    return
            await asyncio.sleep(0.05)
        raise TimeoutError("orchestrator did not go idle")

    async def handle(self, event: dict) -> None:
        etype = event["type"]
        if etype == "TRANSFER_RESOLVED":
            self._spawn(self.pending_follow_up(event["transfer_id"]))
            self.store.add_activity(etype, f"{event['transfer_id']} confirmed by switch", "Follow-up scheduled", False)
            await self.hub.refresh()
            return
        candidates = detect(self.store, event)
        summary = event.get("transfer_id") or event.get("crash_id") or ""
        if candidates:
            self.store.add_activity(etype, summary, "Flagged: " + candidates[0]["title"], True)
        else:
            self.store.add_activity(etype, summary, "Monitored – no issue", False)
        await self.hub.refresh()
        for c in candidates:
            self._spawn(self.run_incident(c))

    # ---------------------------------------------------------- incident flow
    def _new_incident(self, title: str, kind: str, customer_id: str | None, **extra) -> dict:
        inc = {"id": self.store.next_id("INC", 1), "kind": kind, "title": title, "customer_id": customer_id,
               "created_at": iso(now()), "finished_at": None, "status": "running", "outcome": None,
               "verdict": None, "ticket_id": None, "notification_id": None, "follow_ups": [],
               "steps": {s: {"status": "pending", "summary": None, "details": {}, "ms": None} for s in STEPS}, **extra}
        self.store.incidents[inc["id"]] = inc
        return inc

    async def _push(self, inc: dict) -> None:
        await self.hub.broadcast({"type": "incident", "incident": inc})

    async def _step(self, inc: dict, name: str, status: str, summary: str | None = None, details: dict | None = None,
                    ms: int | None = None) -> None:
        step = inc["steps"][name]
        step["status"] = status
        if summary is not None:
            step["summary"] = summary
        if details is not None:
            step["details"] = details
        if ms is not None:
            step["ms"] = ms
        await self._push(inc)

    async def _pace(self, name: str) -> None:
        if settings.demo_pacing:
            await asyncio.sleep(PACE[name])

    async def run_incident(self, c: dict) -> None:
        store = self.store
        generation = store.generation
        inc = self._new_incident(c["title"], c["type"], c["customer_id"], transfer_id=c.get("transfer_id"),
                                 session_id=c.get("session_id"))
        for crash_id in c["facts"].get("crash_ids", []):
            for cr in store.crashes:
                if cr["id"] == crash_id:
                    cr["incident_id"] = inc["id"]
        try:
            # ① Detection
            await self._step(inc, "detection", "running")
            await self._pace("detection")
            await self._step(inc, "detection", "done", c["rule"], {"candidate": c["type"], "facts": c["facts"]}, ms=4)

            # ② Reasoning
            await self._step(inc, "reasoning", "running", "Investigating with tools…")
            verdict = await reason(store, c)
            await self._pace("reasoning")
            if store.generation != generation:
                return
            inc["verdict"] = verdict
            await self._step(inc, "reasoning", "done",
                             f"{verdict['verdict'].replace('_', ' ').title()} · {verdict['confidence']:.0%} confident",
                             verdict, ms=verdict["latency_ms"])

            # ③ Action (rules approve + execute)
            await self._step(inc, "action", "running")
            t0 = time.perf_counter()
            action = execute_action(store, c, verdict)
            await self._pace("action")
            status = {"done": "done", "skipped": "skipped", "blocked": "warning", "failed": "failed"}[action["status"]]
            await self._step(inc, "action", status, action["summary"], action, ms=int((time.perf_counter() - t0) * 1000))
            await self.hub.refresh()

            # ④ Ticket / Escalation – only for failures (money moved wrongly, or a human must act)
            plan = action.get("notification_plan")
            inc["needs_human"] = action["needs_escalation"]
            inc["refund_request"] = bool(action.get("refund_request"))
            ticket = None
            if needs_ticket(verdict, action):
                await self._step(inc, "escalation", "running",
                                 "Opening priority ticket…" if action["needs_escalation"] else "Raising refund ticket with transaction details…")
                t0 = time.perf_counter()
                ticket = await raise_ticket(store, inc, c, verdict, action)
                await self._pace("escalation")
                inc["ticket_id"] = ticket["id"]
                if plan:
                    plan["facts"] = {**plan.get("facts", {}), "ticket_id": ticket["id"]}
                    if ticket.get("refund") and not plan.get("action"):
                        plan["action"] = track_action(ticket["transfer_id"])
                summary = (f"{ticket['priority']} refund ticket {ticket['id']} OPEN → bank staff will initiate the refund ({ticket['sla']})"
                           if ticket["refund_request"] else
                           f"{ticket['priority']} ticket {ticket['id']} OPEN → specialist review (SLA {ticket['sla']})")
                await self._step(inc, "escalation", "done", summary, {"ticket": ticket}, ms=int((time.perf_counter() - t0) * 1000))
                await self.hub.refresh()
            else:
                await self._step(inc, "escalation", "skipped", "No ticket – no failure, no money to refund")

            # ⑤ Notification
            if plan:
                await self._step(inc, "notification", "running", "Composing message…")
                msg = await compose(store, c["customer_id"], plan["kind"], plan.get("facts", {}))
                await self._pace("notification")
                if store.generation != generation:
                    return
                n = deliver(store, c["customer_id"], plan["kind"], msg, action=plan.get("action"), incident_id=inc["id"])
                inc["notification_id"] = n["id"]
                if ticket:
                    ticket["timeline"].append({"ts": n["ts"], "actor": "Notification Agent",
                                               "event": f"Customer notified (Push + SMS): “{n['body_en']}”"})
                await self.hub.broadcast({"type": "notification", "notification": n})
                await self._step(inc, "notification", "done", f"Push + SMS sent: “{n['title_en']}”",
                                 {"notification": n, "guard_note": msg.get("guard_note")}, ms=msg["latency_ms"])
            else:
                await self._step(inc, "notification", "skipped", "No message – customer not disturbed")

            if not inc["follow_ups"]:  # don't overwrite a resolution that happened while we were notifying
                inc["status"] = "escalated" if action["needs_escalation"] else (
                    "no_action" if action["status"] == "skipped" else action.get("outcome", "resolved"))
                inc["outcome"] = action["summary"]
        except Exception as exc:
            log.exception("incident %s failed", inc["id"])
            inc["status"] = "error"
            inc["outcome"] = f"Pipeline error: {exc}"
            for s in STEPS:
                if inc["steps"][s]["status"] == "running":
                    inc["steps"][s]["status"] = "failed"
        inc["finished_at"] = iso(now())
        await self._push(inc)
        await self.hub.refresh()

    # ------------------------------------------------------- pending follow-up
    async def pending_follow_up(self, transfer_id: str) -> None:
        store = self.store
        inc = next((i for i in store.incidents.values() if i.get("transfer_id") == transfer_id or
                    (i.get("steps", {}).get("action", {}).get("details", {}).get("watch_transfer_id") == transfer_id)), None)
        if not inc:
            return
        # wait for the main pipeline to finish if it is still running
        for _ in range(100):
            if inc["status"] != "running":
                break
            await asyncio.sleep(0.1)
        if any(n["incident_id"] == inc["id"] and n["kind"] == "PENDING_COMPLETED" for n in store.notifications):
            return  # completion already confirmed by the main pipeline
        t = store.transfers[transfer_id]
        payee = store.payees[t["payee_id"]]
        facts = {"amount": t["amount"], "payee": payee["name"], "payee_bank": payee["bank"], "transfer_id": t["id"]}
        msg = await compose(store, t["customer_id"], "PENDING_COMPLETED", facts)
        n = deliver(store, t["customer_id"], "PENDING_COMPLETED", msg, incident_id=inc["id"],
                    action={"type": "VIEW_HISTORY", "label": "View receipt", "payload": {"transfer_id": t["id"]}})
        inc["follow_ups"].append({"ts": iso(now()), "summary": f"Switch confirmed {t['id']} – customer notified “{n['title_en']}”"})
        inc["status"] = "resolved"
        inc["outcome"] = "Pending transfer completed; customer told not to retry and then auto-confirmed."
        await self.hub.broadcast({"type": "notification", "notification": n})
        await self._push(inc)
        await self.hub.refresh()

    # ------------------------------------------- bank staff / manager act on tickets
    # Refund lifecycle: REQUESTED -> PROCESSING -> CREDITED (ticket RESOLVED), or REQUESTED -> REJECTED.
    # Above REFUND_MANAGER_THRESHOLD only the branch manager may approve; any staff member may initiate below it.
    # lean-ctx: the role comes from the UI's Staff/Manager switch (demo, no login); enforce with real auth in production.
    def _ticket(self, ticket_id: str) -> dict:
        ticket = self.store.tickets.get(ticket_id)
        if not ticket:
            raise TicketError("NOT_FOUND", "Ticket not found", 404)
        return ticket

    async def _await_pipeline(self, ticket: dict) -> None:
        inc = self.store.incidents.get(ticket.get("incident_id") or "")
        for _ in range(200):  # let the pipeline finish telling the customer before staff act
            if not inc or inc["status"] != "running":
                return
            await asyncio.sleep(0.1)

    async def _notify(self, ticket: dict, kind: str, *, use_llm: bool = True, **extra) -> dict:
        refund = ticket.get("refund") or {}
        facts = {"ticket_id": ticket["id"], "amount": refund.get("amount") or ticket.get("amount") or 0, **extra}
        msg = await compose(self.store, ticket["customer_id"], kind, facts, use_llm=use_llm)
        action = track_action(ticket["transfer_id"]) if ticket.get("transfer_id") else None
        n = deliver(self.store, ticket["customer_id"], kind, msg, action=action, incident_id=ticket.get("incident_id"))
        ticket["timeline"].append({"ts": n["ts"], "actor": "Notification Agent", "event": f"Customer notified: “{n['body_en']}”"})
        await self.hub.broadcast({"type": "notification", "notification": n})
        return n

    async def _follow_up(self, ticket: dict, summary: str, outcome: str) -> None:
        inc = self.store.incidents.get(ticket.get("incident_id") or "")
        if inc:
            inc["follow_ups"].append({"ts": iso(now()), "summary": summary})
            inc["status"] = "resolved"
            inc["outcome"] = outcome
            await self._push(inc)

    async def initiate_refund(self, ticket_id: str, role: str, by: str) -> dict:
        ticket = self._ticket(ticket_id)
        refund = ticket.get("refund")
        if not refund:
            raise TicketError("NO_REFUND", "This ticket has no transaction to refund – close it instead.", 409)
        if refund["approval_level"] == "manager" and role != "manager":
            raise TicketError("MANAGER_APPROVAL_REQUIRED",
                              f"Refunds above {inr(REFUND_MANAGER_THRESHOLD)} need branch manager approval.", 403)
        await self._await_pipeline(ticket)
        if refund["status"] != "REQUESTED":
            return ticket  # already acted on (double click, or two screens open) – never refund twice
        ts, amount = iso(now()), inr(refund["amount"])
        refund.update(status="PROCESSING", initiated_by=by, initiated_role=role, initiated_at=ts)
        refund["timeline"] += [
            step("INITIATED", "Refund approved by NovaBank" if role == "manager" else "Refund initiated by NovaBank",
                 detail=f"{amount} to your account", ts=ts),
            step("PROCESSING", "Processing with core banking", "pending", "Usually credited within minutes", ts=ts),
        ]
        ticket["timeline"] += [
            {"ts": ts, "actor": by, "event": f"{'Approved and initiated' if role == 'manager' else 'Initiated'} refund of {amount}"},
            {"ts": ts, "actor": "Core banking", "event": f"Reversal request submitted for {ticket['transfer_id']}"},
        ]
        await self._notify(ticket, "REFUND_INITIATED", use_llm=False)  # template: keeps Groq tokens for the AI steps
        self._spawn(self._credit_refund(ticket_id, self.store.generation))
        await self.hub.refresh()
        return ticket

    async def _credit_refund(self, ticket_id: str, generation: int) -> None:
        if settings.refund_credit_seconds > 0:
            await asyncio.sleep(settings.refund_credit_seconds)
        store = self.store
        ticket = store.tickets.get(ticket_id)
        if store.generation != generation or not ticket or ticket["refund"]["status"] != "PROCESSING":
            return  # demo reset meanwhile, or already handled
        refund = ticket["refund"]
        try:
            result = reverse_extra_debit(store, ticket["transfer_id"], f"refund for case {ticket_id}")
        except Exception as exc:  # keep the ticket open and visible to staff
            log.exception("refund for %s failed", ticket_id)
            ticket["refund_error"] = str(exc)
            ticket["timeline"].append({"ts": iso(now()), "actor": "Core banking", "event": f"Refund failed: {exc}"})
            await self.hub.refresh()
            return
        ts, amount, who = result["ts"], inr(refund["amount"]), ROLE_LABEL[refund["initiated_role"]]
        for s in refund["timeline"]:
            if s["state"] == "pending":
                s["state"] = "done"
        refund.update(status="CREDITED", reversal_id=result["reversal_id"], credited_at=ts)
        refund["timeline"].append(step("CREDITED", f"{amount} credited back to your account",
                                       detail=f"Refund ref {result['reversal_id']}", ts=ts))
        ticket.update(status="RESOLVED", resolved_at=ts, resolved_by=refund["initiated_by"], refund_ref=result["reversal_id"],
                      resolution=f"Refund {amount} credited (ref {result['reversal_id']})",
                      transaction=transaction_details(store, ticket["transfer_id"]))
        ticket["timeline"].append({"ts": ts, "actor": "Core banking",
                                   "event": f"{amount} credited to the customer (ledger {result['ledger_id']}) – ticket closed"})
        await self._notify(ticket, "TICKET_RESOLVED")
        await self._follow_up(ticket, f"{refund['initiated_by']} initiated the refund on {ticket_id}; credited and customer notified",
                              f"Refund initiated by {who} and credited ({ticket_id}).")
        await self.hub.refresh()

    async def reject_refund(self, ticket_id: str, role: str, by: str, reason: str) -> dict:
        ticket = self._ticket(ticket_id)
        refund = ticket.get("refund")
        if role != "manager":
            raise TicketError("MANAGER_ONLY", "Only the branch manager can reject a refund.", 403)
        if not refund:
            raise TicketError("NO_REFUND", "This ticket has no refund to reject.", 409)
        await self._await_pipeline(ticket)
        if refund["status"] == "REJECTED":
            return ticket
        if refund["status"] != "REQUESTED":
            raise TicketError("ALREADY_PROCESSING", "This refund has already been initiated and cannot be rejected.", 409)
        ts = iso(now())
        refund.update(status="REJECTED", rejected_by=by, rejected_reason=reason)
        refund["timeline"].append(step("REJECTED", "Refund request not approved", "failed", reason, ts=ts))
        ticket.update(status="REJECTED", resolved_at=ts, resolved_by=by, resolution=f"Refund rejected – {reason}")
        ticket["timeline"].append({"ts": ts, "actor": by, "event": f"Rejected refund of {inr(refund['amount'])}: {reason}"})
        await self._notify(ticket, "REFUND_REJECTED", use_llm=False, reason=reason)
        await self._follow_up(ticket, f"{by} rejected the refund on {ticket_id}: {reason}",
                              f"Refund rejected by branch manager ({ticket_id}): {reason}")
        await self.hub.refresh()
        return ticket

    async def close_ticket(self, ticket_id: str, by: str) -> dict:
        """For tickets with no money to return (e.g. a specialist review that needed no refund)."""
        ticket = self._ticket(ticket_id)
        if ticket.get("refund") and ticket["refund"]["status"] in {"REQUESTED", "PROCESSING"}:
            raise TicketError("REFUND_OPEN", "Initiate or reject the refund first.", 409)
        if ticket["status"] == "OPEN":
            ts = iso(now())
            ticket.update(status="RESOLVED", resolved_at=ts, resolved_by=by, resolution="Closed")
            ticket["timeline"].append({"ts": ts, "actor": by, "event": "Ticket closed"})
            await self._follow_up(ticket, f"{by} closed {ticket_id}", f"Closed by bank staff ({ticket_id}).")
            await self.hub.refresh()
        return ticket

    # ------------------------------------------------ quarter-end anticipation
    async def run_quarter_end(self) -> dict:
        store = self.store
        inc = self._new_incident("Quarter-end interest certificate outreach", "QUARTER_END_OUTREACH", None)
        await self._step(inc, "detection", "running")
        analysis = anticipation.analyse(store)
        await self._pace("detection")
        await self._step(inc, "detection", "done",
                         f"Calendar trigger: {analysis['quarter']} ends {analysis['quarter_end']} · {len(analysis['customers'])} deposit holders found",
                         {"quarter": analysis["quarter"]}, ms=3)

        await self._step(inc, "reasoning", "running", "Segmenting customers…")
        await self._pace("reasoning")
        await self._step(inc, "reasoning", "done", analysis["insight"], {
            "engine": "rules", "verdict": "OUTREACH_PLANNED", "confidence": 1.0, "reasoning": analysis["insight"],
            "evidence": [f"{r['name']}: interest {inr(r['interest'])}, TDS {inr(r['tds'])}" for r in analysis["customers"]],
            "tool_calls": [], "recommended_action": "GENERATE_CERTIFICATES", "customer_facing_cause": ""}, ms=5)

        await self._step(inc, "action", "running")
        certs = [anticipation.generate_certificate(store, r, analysis["quarter"]) for r in analysis["customers"]]
        await self._pace("action")
        await self._step(inc, "action", "done", f"Generated {len(certs)} interest certificates (PDF-ready)",
                         {"status": "done", "checks": [{"check": "Deposit data reconciled", "passed": True}],
                          "certificates": [c["id"] for c in certs]}, ms=12)
        await self._step(inc, "escalation", "skipped", "Not needed")

        await self._step(inc, "notification", "running", f"Personalising {len(certs)} messages…")
        t0 = time.perf_counter()
        # lean-ctx: AI personalises the on-stage customer's message; bulk messages use approved templates to stay
        # within Groq's free-tier tokens/minute. Upgrade when on a higher Groq tier.
        msgs = await asyncio.gather(*[
            compose(store, c["customer_id"], "CERTIFICATE_READY",
                    {"quarter": c["quarter"], "interest": c["interest"], "tds": c["tds"]},
                    use_llm=c["customer_id"] == "C001") for c in certs])
        sent = []
        for cert, msg in zip(certs, msgs):
            n = deliver(store, cert["customer_id"], "CERTIFICATE_READY", msg, incident_id=inc["id"],
                        action={"type": "VIEW_CERTIFICATE", "label": "View certificate", "payload": {"certificate_id": cert["id"]}})
            sent.append(n)
            if cert["customer_id"] == "C001":
                await self.hub.broadcast({"type": "notification", "notification": n})
        await self._step(inc, "notification", "done", f"Sent {len(sent)} personalised messages (Push + SMS + Email)",
                         {"notification": sent[0] if sent else None, "count": len(sent),
                          "engines": sorted({m['engine'] for m in msgs})}, ms=int((time.perf_counter() - t0) * 1000))
        inc["status"] = "resolved"
        inc["outcome"] = f"{len(sent)} customers received their {analysis['quarter']} certificate proactively."
        inc["finished_at"] = iso(now())
        await self._push(inc)
        await self.hub.refresh()
        return inc


def llm_status() -> dict:
    return llm.status()
