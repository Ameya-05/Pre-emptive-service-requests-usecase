"""Pre-pitch check: runs every demo scenario end-to-end against the REAL Groq model (uses backend/.env).

Usage (from the backend folder):  .venv\\Scripts\\python scripts\\check_scenarios.py
"""
import os
import sys
import time
import uuid
from pathlib import Path

os.environ.setdefault("DEMO_PACING", "0")
os.environ.setdefault("PENDING_RESOLVE_SECONDS", "20")
GAP = float(os.environ.get("SCENARIO_GAP_SECONDS", "30"))  # pitch-like pacing keeps us under Groq tokens/minute
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app, orchestrator  # noqa: E402

EXPECTED = {
    "1 Normal transfer": (None, None),
    "2 Double debit": ("DUPLICATE_DEBIT", "DUPLICATE_REFUND_RAISED"),
    "3 Debited, not credited": ("DEBITED_NOT_CREDITED", "FAILED_TXN_REFUND_RAISED"),
    "4a Crash, not submitted": ("TRANSFER_NOT_COMPLETED", "RETRY_OFFER"),
    "4b Crash, succeeded": ("TRANSFER_SUCCEEDED", "TRANSFER_CONFIRMED"),
    "5 Limit exceeded": ("LIMIT_DECLINE", "LIMIT_OFFER"),
    "6 Intentional repeat": ("LEGITIMATE_REPEAT", None),
    "7 Pending": ("PENDING_AT_SWITCH", "PENDING_REASSURE"),
}


def main() -> int:
    failures = 0
    with TestClient(app) as c:
        status = c.get("/api/health").json()["llm"]
        print(f"AI engine: {status['mode']}  model: {status.get('model')}  {status.get('reason') or ''}")
        ping = c.post("/api/demo/llm-check").json()
        print(f"Groq connectivity: {ping}\n")

        def idle():
            c.portal.call(orchestrator.idle, 120)

        def send(amount, note="Lunch", session=None):
            return c.post("/api/transfers", json={"payee_id": "P-RAHUL", "amount": amount, "note": note, "mode": "IMPS",
                                                   "mpin": "1234", "session_id": session or uuid.uuid4().hex[:10],
                                                   "idempotency_key": uuid.uuid4().hex}).json()

        def fault(mode):
            c.post("/api/demo/fault", json={"mode": mode})

        def crash(session, screen, draft=None):
            c.post("/api/telemetry/crash", json={"session_id": session, "screen": screen, "draft": draft})

        runs = {
            "1 Normal transfer": lambda: send(5000),
            "2 Double debit": lambda: (fault("double_debit"), send(5000)),
            "3 Debited, not credited": lambda: (fault("debit_no_credit"), send(5000)),
            "4a Crash, not submitted": lambda: (fault("crash_not_submitted"),
                                                [crash("sess-4a", "PAYMENT_SUBMIT", {"payee_id": "P-RAHUL", "amount": 5000, "note": "Rent share", "mode": "IMPS"}) for _ in range(2)]),
            "4b Crash, succeeded": lambda: (fault("crash_after_success"), send(5000, session="sess-4b"),
                                            crash("sess-4b", "PAYMENT_PROCESSING"), crash("sess-4b", "TRANSFER_STATUS")),
            "5 Limit exceeded": lambda: send(200000),
            "6 Intentional repeat": lambda: (send(500, "Lunch"), send(500, "Movie")),
            "7 Pending": lambda: (fault("pending"), send(5000)),
        }
        for i, (name, run) in enumerate(runs.items()):
            if i and GAP:
                time.sleep(GAP)
            c.post("/api/demo/reset")
            t0 = time.perf_counter()
            run()
            idle()
            s = c.get("/api/snapshot").json()
            inc = s["incidents"][0] if s["incidents"] else None
            v = inc["verdict"] if inc else None
            n = s["notifications"][0] if s["notifications"] else None
            want_v, want_n = EXPECTED[name]
            got_v = v["verdict"] if v else None
            got_n = n["kind"] if n else None
            ok = got_v == want_v and got_n == want_n
            failures += 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'}  {name:26s} {time.perf_counter() - t0:5.1f}s")
            if v:
                print(f"      reasoning: {v.get('engine')}/{v.get('mode', '-')} · {got_v} · {v['confidence']:.0%} · {v.get('tokens', '-')} tokens · tools: "
                      f"{', '.join(t['tool'] for t in v.get('tool_calls', [])) or '-'}")
                if v.get("fallback_reason"):
                    print(f"      fallback reason: {v['fallback_reason']}")
                print(f"      why: {v['reasoning'][:220]}")
            if n:
                print(f"      message ({n['engine']}): {n['body_en']}")
                print(f"      हिंदी: {n['body_hi']}")
            if not ok:
                print(f"      expected verdict={want_v} notification={want_n}")
            print()

        c.post("/api/demo/reset")
        c.post("/api/demo/quarter-end")
        s = c.get("/api/snapshot").json()
        ok = s["metrics"]["certificates_sent"] == 5
        failures += 0 if ok else 1
        n = s["notifications"][0]
        print(f"{'PASS' if ok else 'FAIL'}  8 Quarter-end certificates   message ({n['engine']}): {n['body_en']}")
        c.post("/api/demo/reset")
    print(f"\n{'ALL SCENARIOS PASSED' if failures == 0 else f'{failures} SCENARIO(S) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
