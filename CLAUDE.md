# CLAUDE.md

Guidance for Claude Code (and anyone using it) when working in this repository.

## What this is

NovaBank Proactive Service AI: a demo for a customer pitch of the "Pre-Emptive Service Requests" banking use case.
Priya sends money to Rahul. When the transfer goes wrong, a pipeline of AI agents detects it, works out what
happened, raises a ticket and tells the customer before they complain. Everything is fictional and synthetic.

Priorities, in order: **reliable on stage → easy for an audience to follow → business impact**. Production
architecture comes after these.

## Read before changing things

| Task | Read first |
|---|---|
| Any change | [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) (where each thing lives) |
| Refunds, tickets, notifications, thresholds | [BUSINESS_RULES.md](BUSINESS_RULES.md) |
| Backend flow, states, events | [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md) |
| Agents, AI reasoning, new scenario | [backend/AGENTS.md](backend/AGENTS.md) |
| Endpoints / WebSocket messages | [backend/API.md](backend/API.md) |
| UI components | [frontend/COMPONENTS.md](frontend/COMPONENTS.md), [frontend/STATE_AND_API.md](frontend/STATE_AND_API.md) |
| Unknown banking term | [GLOSSARY.md](GLOSSARY.md) |

## Commands

Windows, run from the folder shown.

```
# backend/
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload   # API on :8000
.venv\Scripts\python -m pytest -q                                   # 20 offline tests (no Groq needed)
.venv\Scripts\python scripts\check_scenarios.py                     # every scenario on live Groq, ~5 min

# frontend/
npm run dev         # UI on :5173, proxies /api and /ws to :8000
npm run typecheck   # tsc --noEmit
npm run build       # typecheck + vite build
```

`start.bat` at the root installs dependencies and starts both servers.

## Stack

- **Backend:** Python 3.11+, FastAPI, asyncio. All data lives in memory ([backend/app/store.py](backend/app/store.py)); restarting the server or **Reset demo** wipes it and reseeds.
- **AI:** Groq `openai/gpt-oss-120b` ([backend/app/llm.py](backend/app/llm.py)).
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind v4 (theme colours in `src/index.css` `@theme`), framer-motion, lucide-react, recharts.

## Rules you must not break

These are decisions the project owner made. Don't change them unless asked.

1. **Agents never move money.** They verify the failure, raise an OPEN ticket and tell the customer "3-5 working days". A bank employee initiates the refund from the ticket. Don't add auto-refunds.
2. **Refunds above ₹50,000** (`REFUND_MANAGER_THRESHOLD`) go only to the branch manager, who approves or rejects with a reason. The reason is sent to the customer. Refunds of ₹50,000 or less can be initiated by any staff member.
3. **Refunds are idempotent.** A ticket can never be refunded twice.
4. **Tickets only for real failures.** A successful or legitimate transfer gets no ticket and no alert.
5. **Check before retry.** After an app crash, check the transfer status before offering a retry, so the customer never pays twice.
6. **Confidence gate:** refund tickets, retry offers and limit offers need AI confidence ≥ `CONFIDENCE_THRESHOLD` (0.75).
7. **Message guardrails:** customer messages never contain links and never ask for a PIN/OTP. They always include the amount and the ticket reference. Hindi text is in Devanagari.
8. **Use Groq `openai/gpt-oss-120b` only.** Don't switch the reasoning to Claude or another model.
9. **Keep the three reasoning layers:** agentic tool-calling → evidence mode → rule fallback. The demo must work with no key, with Groq down, and when Groq is rate-limited.

## Gotchas

- **Groq free tier:** ~8,000 tokens/min; one incident uses 2-7k. Staff-triggered messages and bulk certificates use templates to save tokens. Don't add Groq calls to these paths.
- **Tests run offline:** `tests/conftest.py` sets `LLM_DISABLED=1`, `DEMO_PACING=0` and short timers. Don't make tests depend on Groq. After changing AI prompts or tools, run `scripts/check_scenarios.py` and read its `reasoning:` line for each scenario.
- **Reset safety:** `Store.generation` changes on reset. Background tasks must check it so that old work never writes into new data.
- **`backend/.env.example` is missing**, although `start.bat` tries to copy it. Create `backend/.env` by hand. Never commit `.env`.
- **Hidden UI:** the Impact dashboard, the Before vs after tabs and the engine badge are commented out in [frontend/src/App.tsx](frontend/src/App.tsx). Leave them hidden unless asked.
- **Known open issues** (don't silently "fix"; ask first): the "3-5 working days" promise conflicts with RBI T+1 reversal rules, and AI-written SMS would need TRAI DLT templates. There is no login (Staff/Manager is a demo switch) and no database. See [BUSINESS_RULES.md](BUSINESS_RULES.md) §11.

## Adding a scenario

Follow the checklist in [backend/AGENTS.md](backend/AGENTS.md) ("Adding a new scenario"). It touches the transfer
engine fault modes, detection, reasoning tools, action, notification, the Presenter panel and tests.

## Keep docs in sync

The docs sit next to the code: root, `backend/` and `frontend/`. Don't put them in `docs/`, which holds only the
proposal PDF. When you change behaviour, update the matching markdown file in the same change. Examples: endpoints
go in `backend/API.md`, rules in `BUSINESS_RULES.md`, the test count in the READMEs and `backend/TESTING.md`.

## Style

- Backend: async FastAPI. Errors are returned as the documented error shape with a code (see [backend/API.md](backend/API.md)).
- Frontend: all HTTP goes through `src/api.ts` (throws `ApiError`), live data through the `useLive` hook, and shared types live in `src/types.ts`. Don't call `fetch` directly from components.
- User-facing text should be in plain language, because a non-technical audience watches the demo.
