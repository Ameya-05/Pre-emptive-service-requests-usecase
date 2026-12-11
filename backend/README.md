# Backend

Python **FastAPI** server that plays the bank and runs the AI agents. It does four things:

- **Fakes the bank:** customers, accounts, ledger and transfers, kept in memory.
- **Breaks transfers on purpose** when the presenter arms a fault.
- **Runs the AI agents** that notice the problem and handle it.
- **Pushes every step live** to the browser over a WebSocket.

AI reasoning uses **Groq** with the model `openai/gpt-oss-120b`. Without a Groq key, everything still works using rule-based logic.

| Read next | For |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How a transfer flows through the system |
| [AGENTS.md](AGENTS.md) | What each agent does and its rules |
| [API.md](API.md) | Every endpoint and WebSocket message |
| [TESTING.md](TESTING.md) | How to test, and how to check against live Groq |
| [../BUSINESS_RULES.md](../BUSINESS_RULES.md) | Rules you must not break |

---

## Requirements

- Python **3.11+**
- A Groq API key (optional): https://console.groq.com

Packages ([requirements.txt](requirements.txt)): `fastapi`, `uvicorn[standard]`, `groq`, `python-dotenv`, `pydantic`, `pytest`, `httpx`.

## Setup (first time)

From the `backend` folder:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

You can also run `start.bat` from the project root, which does this for you.

Then create **`backend\.env`** (see Settings below). The smallest working file is:

```
GROQ_API_KEY=your-key-here
GROQ_MODEL=openai/gpt-oss-120b
```

> `start.bat` tries to copy `backend\.env.example` to `.env`, but `.env.example` is **not in the project at the moment**, so create `.env` by hand. `.env` is git-ignored: never commit it.

## Run

```
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Add `--reload` while developing so the server restarts when you save a file.

Check it works:
- http://127.0.0.1:8000/api/health shows whether the AI engine is `groq` or `fallback`.
- http://127.0.0.1:8000/docs is FastAPI's built-in interactive API page.

The UI runs separately (see [../frontend/README.md](../frontend/README.md)) and reaches this server through the Vite proxy.

> **Restarting the server wipes all data.** Everything is in memory. **Reset demo** (`POST /api/demo/reset`) also reseeds the data.

## Settings (`backend\.env`)

All settings are optional. Defaults live in [app/config.py](app/config.py).

| Setting | Default | What it does |
|---|---|---|
| `GROQ_API_KEY` | *(empty)* | Groq key. Empty, or a placeholder starting with `gsk_your`, means the AI is off and rules are used. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model name. Don't change it: the project is built and tested for this model. |
| `LLM_DISABLED` | `false` | `1`/`true` forces rule-based mode even if a key is set. |
| `LLM_TIMEOUT_SECONDS` | `25` | Timeout for one Groq call. |
| `GROQ_REASONING_EFFORT` | `medium` | `low`, `medium` or `high`. Higher means slower and uses more tokens. |
| `MAX_RATE_LIMIT_WAIT_SECONDS` | `6` | If Groq says "retry after N s" and N is at most this value, wait and retry once. Otherwise fall back to rules. |
| `DEMO_PACING` | `true` | Short pauses between pipeline steps so an audience can follow. Tests turn it off. |
| `CONFIDENCE_THRESHOLD` | `0.75` | Minimum AI confidence before a refund ticket, retry or limit offer is allowed. |
| `PENDING_RESOLVE_SECONDS` | `12` | How long a "pending" transfer waits before it completes. |
| `REFUND_CREDIT_SECONDS` | `4` | Delay between "refund initiated" and "refund credited". |
| `COST_PER_COMPLAINT_INR` | `250` | Dashboard assumption: cost of handling one complaint. |
| `PENALTY_PER_DAY_INR` | `100` | Dashboard assumption: RBI compensation per day of delay. |
| `PENALTY_DAYS_AVOIDED` | `5` | Dashboard assumption: days of penalty avoided per fixed failure. |

Fixed constants in [app/config.py](app/config.py) (change them in code, not in `.env`):

| Constant | Value | Meaning |
|---|---|---|
| `DEMO_MPIN` | `1234` | The only MPIN that works |
| `PRIMARY_CUSTOMER` / `PRIMARY_ACCOUNT` | `C001` / `A-PRIYA` | Priya, the on-screen customer |
| `MAX_DAILY_LIMIT` | `500000` | Highest self-service daily limit (₹5,00,000) |
| `REFUND_MANAGER_THRESHOLD` | `50000` | Refunds above ₹50,000 need the branch manager |

## Groq rate limits

On the free tier, `gpt-oss-120b` allows about **8,000 tokens per minute**. One incident uses roughly 2,000–7,000 tokens. That is why:

- you should leave **about 30 seconds between scenarios** during a demo;
- staff-triggered messages ("refund started", "refund rejected") and bulk certificate messages use templates, to save tokens;
- when the limit is hit, that incident is handled by rules, and the console labels it "Rule engine · AI unavailable".

A paid Groq tier removes this problem.

## Common commands

```
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload   # run (dev)
.venv\Scripts\python -m pytest -q                                   # 20 offline tests
.venv\Scripts\python scripts\check_scenarios.py                     # all scenarios on real Groq (~5 min)
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| UI stuck on "Connecting to the NovaBank AI backend…" | The backend isn't running on port 8000. Start it and check `/api/health`. |
| UI shows an amber "backend is running old code" banner | An old server is still running. Close it and start again. |
| Console says "Rule engine" instead of Groq | No key, `LLM_DISABLED=1`, Groq unreachable, or rate limit hit. In the UI open **Presenter → Test Groq connection**; the result shows the last error. |
| `Rate limit (tokens/minute)` in the last error | Wait about 30–60 s between scenarios. |
| `Port 8000 already in use` | Another backend window is still open. Close it. |
| Terminal shows WinError 10053/10054 | Harmless (the browser closed a socket). The app already filters most of these. |
| Data disappeared | The server was restarted or **Reset demo** was pressed. The store is in memory only. |
