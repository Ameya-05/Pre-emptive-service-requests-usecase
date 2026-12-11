# Project structure

Every folder and file in the project, with one line on what it does. The last section, "Where do I change…?", tells you which file to open for common tasks.

```
Bank Ai/
├── README.md                  Start here: what the demo is, how to run it, pitch script
├── PROJECT_STRUCTURE.md       This file
├── BUSINESS_RULES.md          Rules the code must keep (refunds, approvals, messages)
├── GLOSSARY.md                Banking and project terms
├── start.bat                  One-click launcher for Windows (installs, starts both servers, opens browser)
├── .gitignore                 Keeps .env, .venv, node_modules, dist and caches out of git
│
├── docs/
│   └── Pre-Emptive Service Requests.pdf   Business use-case document (not code documentation)
│
├── backend/                   Python · FastAPI · Groq LLM
│   ├── README.md              Setup, run, settings (.env), troubleshooting
│   ├── ARCHITECTURE.md        How the backend works end to end
│   ├── AGENTS.md              Each AI agent: inputs, outputs, rules
│   ├── API.md                 REST endpoints and WebSocket messages
│   ├── TESTING.md             Offline tests and the live Groq check
│   ├── requirements.txt       Python packages
│   ├── .env                   Your settings and Groq key (git-ignored, never commit)
│   │
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py            FastAPI app: every REST route, the /ws WebSocket, request models
│   │   ├── config.py          Reads backend/.env into `settings`; fixed constants (MPIN, limits, ₹50,000 threshold)
│   │   ├── store.py           In-memory "bank": customers, accounts, ledger, transfers, tickets… plus seed data and fault modes
│   │   ├── transfer_engine.py Mock money transfer: state machine, fault injection, idempotency, refund (reversal) API
│   │   ├── events.py          EventBus (backend events queue) and Hub (WebSocket broadcast to the browser)
│   │   ├── orchestrator.py    Reads events, runs the 5-step agent pipeline, handles staff/manager refund actions
│   │   ├── llm.py             Groq client: tool-calling loop, JSON calls, rate-limit and error handling
│   │   ├── metrics.py         Numbers for the Impact dashboard (savings, issues caught, etc.)
│   │   ├── utils.py           Time helpers, ₹ formatting, working-day maths, tracker steps, RRN generator
│   │   │
│   │   └── agents/
│   │       ├── __init__.py
│   │       ├── detection.py     ① Rules that flag a possible problem (no AI)
│   │       ├── reasoning.py     ② Decides what really happened (Groq with tools → evidence mode → rules)
│   │       ├── tools.py         Read-only lookups the Reasoning Agent can call (ledger, session, limits…)
│   │       ├── action.py        ③ Rule checks on the AI's recommendation; decides what to tell the customer
│   │       ├── escalation.py    ④ Raises tickets with the full transaction record and the refund tracker
│   │       ├── notification.py  ⑤ Writes the customer message (EN + HI) with guardrails and templates
│   │       └── anticipation.py  ⑥ Quarter-end interest certificates (calendar-driven, no problem needed)
│   │
│   ├── tests/
│   │   ├── conftest.py        Forces offline, fast, rule-based mode for tests
│   │   ├── test_scenarios.py  Every demo scenario end to end through the real API
│   │   └── test_llm_path.py   Groq code path with a fake client, plus message guardrails
│   │
│   └── scripts/
│       └── check_scenarios.py Runs every scenario against the REAL Groq model (before a pitch)
│
└── frontend/                  React 18 · TypeScript · Vite · Tailwind CSS v4
    ├── README.md              Setup, scripts, styling, conventions
    ├── COMPONENTS.md          What each screen/panel shows and does
    ├── STATE_AND_API.md       How data reaches the UI (snapshot + WebSocket), api.ts, types.ts
    ├── index.html             HTML shell
    ├── package.json           npm scripts and dependencies
    ├── tsconfig.json          TypeScript settings
    ├── vite.config.ts         Dev server on port 5173; proxies /api and /ws to the backend on 8000
    │
    └── src/
        ├── main.tsx           React entry point
        ├── App.tsx            Page layout, top bar, tabs, Staff/Manager role, Presenter shortcut
        ├── useLive.ts         Hook: loads the snapshot and listens to the WebSocket
        ├── api.ts             Every call to the backend REST API
        ├── types.ts           TypeScript types that mirror the backend's JSON
        ├── format.ts          ₹ and time formatting
        ├── index.css          Tailwind import, theme colours (ink-*), small utility classes
        │
        └── components/
            ├── PhoneApp.tsx       Priya's mobile banking app (transfer flow, history, inbox, trackers, crash)
            ├── AgentConsole.tsx   Live AI pipeline view and activity feed; EngineBadge
            ├── SidePanels.tsx     Receiver panel, ledger panel, ticket board and ticket card, Staff/Manager switch
            ├── BankOps.tsx        "Bank operations" tab: full-width staff queue or manager approvals
            ├── Tracker.tsx        Step-by-step tracker used for payments and refunds
            ├── PresenterPanel.tsx Hidden presenter controls: arm scenarios, reset, language, Groq test
            ├── Dashboard.tsx      Impact dashboard and ROI calculator (tab currently hidden)
            └── BeforeAfter.tsx    "Before vs after" animation (tab currently hidden)
```

Not in git (created on your machine): `backend/.venv/`, `backend/.env`, `backend/.pytest_cache/`, `frontend/node_modules/`, `frontend/dist/`.

## Where do I change…?

| I want to… | Open |
|---|---|
| Add or change an API route | [backend/app/main.py](backend/app/main.py) and [backend/API.md](backend/API.md) |
| Change how a fault behaves (double debit, timeout, pending…) | [backend/app/transfer_engine.py](backend/app/transfer_engine.py), list in [backend/app/store.py](backend/app/store.py) (`FAULT_MODES`) |
| Change demo customers, payees, balances or history | `_seed()` in [backend/app/store.py](backend/app/store.py) |
| Change what gets flagged | [backend/app/agents/detection.py](backend/app/agents/detection.py) |
| Change the AI prompt, verdicts or tools per issue type | [backend/app/agents/reasoning.py](backend/app/agents/reasoning.py) |
| Change the safety checks before acting | [backend/app/agents/action.py](backend/app/agents/action.py) |
| Change ticket content, priority or SLA | [backend/app/agents/escalation.py](backend/app/agents/escalation.py) |
| Change a customer message or a guardrail | [backend/app/agents/notification.py](backend/app/agents/notification.py) |
| Change refund approve/reject logic | [backend/app/orchestrator.py](backend/app/orchestrator.py) (`initiate_refund`, `reject_refund`) |
| Change a setting (timeouts, thresholds, pacing) | `backend/.env`, defaults in [backend/app/config.py](backend/app/config.py) |
| Change the phone app | [frontend/src/components/PhoneApp.tsx](frontend/src/components/PhoneApp.tsx) |
| Change the ticket card or staff/manager buttons | [frontend/src/components/SidePanels.tsx](frontend/src/components/SidePanels.tsx) |
| Add a scenario to the Presenter panel | `SCENARIOS` in [frontend/src/components/PresenterPanel.tsx](frontend/src/components/PresenterPanel.tsx) |
| Show or hide a tab | `tabs` in [frontend/src/App.tsx](frontend/src/App.tsx) |
| Add a field the UI reads from the backend | Backend code, then [frontend/src/types.ts](frontend/src/types.ts) |
