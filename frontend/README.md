# Frontend

The demo's single web page. It shows four things side by side:

- Priya's **mobile banking app**
- the **AI Agent Console**, which shows the agents working live
- the **receiver, ledger and ticket panels**
- a **Bank operations** tab for staff and the branch manager

It holds no banking logic of its own. Everything comes from the backend (see [../backend/README.md](../backend/README.md)).

| Read next | For |
|---|---|
| [COMPONENTS.md](COMPONENTS.md) | What each screen and panel does |
| [STATE_AND_API.md](STATE_AND_API.md) | How data gets from the backend into the UI |
| [../backend/API.md](../backend/API.md) | The endpoints the UI calls |

---

## Stack

| Tool | Used for |
|---|---|
| **React 18** + **TypeScript** | UI |
| **Vite 6** | Dev server and build |
| **Tailwind CSS v4** (`@tailwindcss/vite`) | Styling. There is no `tailwind.config` file; theme colours are in [src/index.css](src/index.css) under `@theme` |
| **framer-motion** | Animations (screens, banners, Presenter drawer) |
| **lucide-react** | Icons |
| **recharts** | Charts on the Impact dashboard |

## Setup and run

Requires **Node.js 18+**. From the `frontend` folder:

```
npm install
npm run dev
```

Open **http://localhost:5173**.

The **backend must also be running on port 8000**. [vite.config.ts](vite.config.ts) proxies `/api` and `/ws` to `127.0.0.1:8000`, so the code always uses relative paths like `/api/snapshot`. No `.env` is needed in the frontend.

Or run `start.bat` in the project root to start both.

## Scripts

| Command | Does |
|---|---|
| `npm run dev` | Dev server with hot reload on port 5173 (normal way to run the demo) |
| `npm run typecheck` | TypeScript check only. **Run it before you commit.** It is the frontend's only automated check |
| `npm run build` | Typecheck, then build to `dist/` |
| `npm run preview` | Serve the built `dist/` |

> There is no production hosting set up. A built `dist/` still needs `/api` and `/ws` to reach the backend on the same host.

## Page layout

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│ NovaBank · Proactive Service AI   [Live demo] [Bank operations]   ● Live [Presenter]│
├───────────────┬────────────────────────────────────┬─────────────────────────────┤
│  PhoneApp     │  AgentConsole                      │  ReceiverPanel              │
│  (Priya)      │  pipeline ① → ⑤, verdict, message  │  LedgerPanel                │
│               │  + activity feed                   │  TicketBoard (Staff/Manager)│
└───────────────┴────────────────────────────────────┴─────────────────────────────┘
                                              PresenterPanel slides in from the right
```

- **Live demo** tab: the three columns above. On smaller screens the right column moves underneath.
- **Bank operations** tab: [BankOps.tsx](src/components/BankOps.tsx), a full-width ticket queue.
- **Impact dashboard** and **Before vs after** tabs: the components exist but are **hidden** (commented out in `tabs` in [src/App.tsx](src/App.tsx)). The **AI engine badge** in the header is also commented out. To show them again, uncomment those lines.

Keyboard: **Ctrl + Shift + P** opens or closes the Presenter panel. **Esc** closes it.

## Conventions

- **The backend is the source of truth.** Read money, statuses and trackers from the snapshot. Never work them out in the UI.
- **No optimistic updates.** Call `api.something()`. The backend then sends `refresh`, and the UI updates itself.
- **All backend calls go through [src/api.ts](src/api.ts)**, and all backend shapes are typed in [src/types.ts](src/types.ts). If you add a field in the backend, add it to `types.ts` too.
- **Styling:** Tailwind classes inline in the JSX. The bank screens use the dark `ink-*` theme colours; the phone uses a light theme.
- **Customer text on the phone** comes from the notification itself (`title_en`/`body_en` or `title_hi`/`body_hi`, chosen by `snap.demo.language`). Don't hard-code message text in the UI.
- **Demo identities:** the Staff/Manager switch uses fixed names (`STAFF_NAME` in [SidePanels.tsx](src/components/SidePanels.tsx)). There is no login.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "Connecting to the NovaBank AI backend…" never goes away | The backend isn't running on port 8000 |
| Red **Reconnecting** dot in the header | The WebSocket is down. The UI polls every 3 s and reconnects by itself. Check the backend window for errors |
| Amber "backend is running old code" banner | An outdated backend is running. Restart it |
| Changes in the bank panels don't appear on the phone | They should. The phone reads the same snapshot. Check that the browser console has no errors |
