"""NovaBank Proactive Service demo – FastAPI app (REST + WebSocket)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import metrics
from .config import DEMO_MPIN, MAX_DAILY_LIMIT, PRIMARY_ACCOUNT, PRIMARY_CUSTOMER, REFUND_MANAGER_THRESHOLD, settings
from .events import EventBus, Hub
from .llm import LLMError, llm
from .orchestrator import Orchestrator, TicketError
from .store import FAULT_MODES, Store
from .transfer_engine import TransferError, create_transfer, public_transfer, record_crash

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

store = Store()
bus = EventBus()
hub = Hub()
orchestrator = Orchestrator(store, bus, hub)


def _quiet_disconnects(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """Windows' Proactor loop logs a browser closing a socket (tab refresh, WebSocket reconnect) as an ERROR
    traceback (WinError 10053/10054). It is harmless – drop just those, keep every other error."""
    if isinstance(context.get("exception"), (ConnectionAbortedError, ConnectionResetError)):
        return
    loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(_: FastAPI):
    asyncio.get_running_loop().set_exception_handler(_quiet_disconnects)
    bus.queue = asyncio.Queue()  # bind to the running event loop
    orchestrator.tasks = set()
    task = asyncio.create_task(orchestrator.run())
    logging.getLogger("novabank").info("AI engine: %s", llm.status())
    yield
    task.cancel()


app = FastAPI(title="NovaBank Proactive Service AI", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(TransferError)
@app.exception_handler(TicketError)
async def coded_error(_, exc: TransferError | TicketError):
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


# ------------------------------------------------------------------ models
class TransferIn(BaseModel):
    payee_id: str
    amount: float = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=60)
    mode: str = Field(default="IMPS", pattern="^(IMPS|UPI|NEFT)$")
    mpin: str = Field(min_length=4, max_length=6)
    session_id: str = Field(min_length=4, max_length=64)
    idempotency_key: str = Field(min_length=4, max_length=64)


class CrashIn(BaseModel):
    session_id: str = Field(min_length=4, max_length=64)
    screen: str = Field(max_length=40)
    draft: dict | None = None


class LimitIn(BaseModel):
    new_limit: float = Field(gt=0)
    mpin: str


class FaultIn(BaseModel):
    mode: str


class LanguageIn(BaseModel):
    language: str = Field(pattern="^(en|hi)$")


class StaffActionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)  # "   " must not pass as a rejection reason
    role: str = Field(pattern="^(staff|manager)$")
    by: str = Field(min_length=2, max_length=40)


class RejectIn(StaffActionIn):
    reason: str = Field(min_length=5, max_length=140)


# ------------------------------------------------------------------ routes
@app.get("/api/snapshot")
def snapshot():
    acct = store.accounts[PRIMARY_ACCOUNT]
    rahul = store.accounts["EXT-RAHUL"]
    incidents = sorted(store.incidents.values(), key=lambda i: i["created_at"], reverse=True)[:30]
    return {
        "bank": {"name": "NovaBank"},
        "customer": store.customers[PRIMARY_CUSTOMER],
        "account": {**acct, "used_today": store.used_today(PRIMARY_ACCOUNT), "max_limit": MAX_DAILY_LIMIT},
        "payees": list(store.payees.values()),
        "ledger": store.ledger_for(PRIMARY_ACCOUNT, 40),
        "receiver": {"name": rahul["holder"], "bank": rahul["bank"], "account": rahul["number_masked"],
                     "balance": rahul["balance"], "credits": store.ledger_for("EXT-RAHUL", 8)},
        "tickets": sorted(store.tickets.values(), key=lambda t: t["created_at"], reverse=True),
        "transfers": [public_transfer(store, t) for t in sorted(
            (t for t in store.transfers.values() if not t.get("seeded") and t["customer_id"] == PRIMARY_CUSTOMER),
            key=lambda t: t["created_at"], reverse=True)[:20]],
        "incidents": incidents,
        "notifications": [n for n in store.notifications if n["customer_id"] == PRIMARY_CUSTOMER],
        "activity": store.activity[:25],
        "metrics": metrics.compute(store),
        "demo": {"fault_mode": store.fault_mode, "fault_modes": FAULT_MODES, "language": store.language,
                 "llm": llm.status(), "mpin_hint": DEMO_MPIN, "refund_manager_threshold": REFUND_MANAGER_THRESHOLD},
    }


@app.post("/api/transfers")
async def post_transfer(body: TransferIn):
    return await create_transfer(store, bus, hub, payee_id=body.payee_id, amount=body.amount, note=body.note.strip(),
                                 mode=body.mode, mpin=body.mpin, session_id=body.session_id,
                                 idempotency_key=body.idempotency_key)


@app.get("/api/transfers/{transfer_id}")
def get_transfer(transfer_id: str):
    t = store.transfers.get(transfer_id)
    if not t:
        raise HTTPException(404, "transfer not found")
    return public_transfer(store, t)


@app.post("/api/telemetry/crash")
async def post_crash(body: CrashIn):
    crash = record_crash(store, bus, session_id=body.session_id, screen=body.screen, draft=body.draft)
    await hub.refresh()
    return crash


@app.post("/api/account/limit")
async def raise_limit(body: LimitIn):
    if body.mpin != DEMO_MPIN:
        raise HTTPException(400, "Incorrect MPIN")
    if body.new_limit > MAX_DAILY_LIMIT:
        raise HTTPException(400, f"Self-service limit cannot exceed {MAX_DAILY_LIMIT}")
    store.accounts[PRIMARY_ACCOUNT]["daily_limit"] = float(body.new_limit)
    await hub.refresh()
    return {"daily_limit": body.new_limit}


@app.post("/api/notifications/{notification_id}/read")
async def mark_read(notification_id: str):
    for n in store.notifications:
        if n["id"] == notification_id:
            n["read"] = True
    await hub.refresh()
    return {"ok": True}


@app.get("/api/certificates/{cert_id}")
def get_certificate(cert_id: str):
    cert = store.certificates.get(cert_id)
    if not cert:
        raise HTTPException(404, "certificate not found")
    return cert


@app.post("/api/tickets/{ticket_id}/refund/initiate")
async def initiate_refund(ticket_id: str, body: StaffActionIn):
    return await orchestrator.initiate_refund(ticket_id, body.role, body.by)


@app.post("/api/tickets/{ticket_id}/refund/reject")
async def reject_refund(ticket_id: str, body: RejectIn):
    return await orchestrator.reject_refund(ticket_id, body.role, body.by, body.reason)


@app.post("/api/tickets/{ticket_id}/close")
async def close_ticket(ticket_id: str, body: StaffActionIn):
    return await orchestrator.close_ticket(ticket_id, body.by)


# ------------------------------------------------------------- presenter
@app.post("/api/demo/fault")
async def set_fault(body: FaultIn):
    if body.mode not in FAULT_MODES:
        raise HTTPException(400, f"unknown fault mode {body.mode}")
    store.fault_mode = body.mode
    await hub.refresh()
    return {"fault_mode": store.fault_mode}


@app.post("/api/demo/language")
async def set_language(body: LanguageIn):
    store.language = body.language
    await hub.refresh()
    return {"language": store.language}


@app.post("/api/demo/reset")
async def reset():
    store.reset()
    while not bus.queue.empty():
        bus.queue.get_nowait()
    await hub.broadcast({"type": "reset"})
    await hub.refresh()
    return {"ok": True}


@app.post("/api/demo/quarter-end")
async def quarter_end():
    inc = await orchestrator.run_quarter_end()
    return {"incident_id": inc["id"]}


@app.post("/api/demo/llm-check")
async def llm_check():
    if not llm.available:
        return {"ok": False, **llm.status()}
    try:
        return await llm.ping()
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/health")
def health():
    return {"ok": True, "llm": llm.status(), "pacing": settings.demo_pacing}


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()  # keep-alive pings from the client
    except WebSocketDisconnect:
        hub.disconnect(websocket)
    except Exception:
        hub.disconnect(websocket)
