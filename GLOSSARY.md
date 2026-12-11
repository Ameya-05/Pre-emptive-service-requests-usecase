# Glossary

Terms you will see in the code, the UI and the docs.

## Banking terms

| Term | Meaning |
|---|---|
| **CBS** | Core Banking System: the bank's main system of record for accounts and balances. In the demo, `store.py` plays this role. |
| **Ledger** | The list of every debit and credit on an account, with the balance after each one. |
| **Debit / Credit** | Money taken out of an account / money put into an account. |
| **Reversal** | A credit that returns money taken by mistake. In the code, a refund is posted as a reversal (`category: "reversal"`). |
| **RRN** | Retrieval Reference Number: a 12-digit ID that follows one payment through the banking network. **Two debits with the same RRN = a duplicate debit.** |
| **IMPS** | Immediate Payment Service: instant bank-to-bank transfer, available 24×7. |
| **UPI** | Unified Payments Interface: instant payments using an ID such as `name@bank`. |
| **NEFT** | National Electronic Funds Transfer: a bank transfer settled in batches, not instant. |
| **IFSC** | Indian Financial System Code: identifies a bank branch, e.g. `NOVA0000812`. |
| **MPIN** | Mobile banking PIN that authorises a payment. Demo MPIN: `1234`. |
| **Payee / Beneficiary** | The person receiving the money (Rahul in the demo). |
| **Beneficiary bank** | The receiver's bank (Bharat Bank for Rahul). |
| **Payment switch** | The network that routes a payment between banks (NPCI in India). |
| **NPCI** | National Payments Corporation of India: runs UPI and IMPS. |
| **Debited, not credited** | The sender's money left their account, but the receiver never got it (usually a timeout at the receiver's bank). |
| **Double debit / duplicate debit** | The sender was charged twice for one payment, usually because the switch retried. |
| **Pending** | The payment was sent, but the network hasn't confirmed it yet. |
| **Daily limit** | The maximum the customer can transfer in one day (Priya: ₹1,00,000, can be raised to ₹5,00,000). |
| **Mandate / SI / AutoPay** | A standing instruction that pays automatically, e.g. a monthly SIP or rent. |
| **SIP** | Systematic Investment Plan: a monthly mutual fund investment. |
| **FD / RD** | Fixed Deposit / Recurring Deposit. |
| **TDS** | Tax Deducted at Source on interest. It applies when yearly interest is above ₹40,000 (₹50,000 for senior citizens). |
| **Form 16A** | The TDS certificate a customer uses when filing tax. |
| **Quarter / FY** | Indian financial year runs April–March. Q1 = Apr–Jun, Q2 = Jul–Sep, Q3 = Oct–Dec, Q4 = Jan–Mar. |
| **RBI** | Reserve Bank of India: the banking regulator. |
| **TAT** | Turnaround Time: the RBI's deadline for fixing a failed transaction (see [BUSINESS_RULES.md](BUSINESS_RULES.md) §11). |
| **T+1** | The day after the transaction day. |
| **TRAI DLT** | Telecom regulator's system where companies must pre-register SMS templates. |
| **SLA** | Service Level Agreement: how quickly a ticket must be handled. |
| **P1 / P2** | Ticket priority. P1 = money failure (urgent), P2 = needs a specialist's review. |
| **PAN** | Permanent Account Number: Indian tax ID (masked in the demo). |
| **HNI** | High Net-worth Individual: a customer segment. |

## Project terms

| Term | Meaning |
|---|---|
| **NovaBank** | The fictional bank in the demo. Bharat Bank and Metro Bank are fictional too. |
| **Priya Sharma (C001)** | The demo customer. Her account ID is `A-PRIYA`. Her phone is the one on screen. |
| **Rahul Sharma** | Priya's brother at Bharat Bank, the usual payee (`P-RAHUL`). |
| **Fault mode** | What will go wrong with the **next** transfer, set from the Presenter panel (`normal`, `double_debit`, `debit_no_credit`, `pending`, `crash_not_submitted`, `crash_after_success`). |
| **Arm (a scenario)** | Pick a fault mode in the Presenter panel before acting on the phone. |
| **Event** | A message on the backend event bus, e.g. `TRANSFER_FAILED` or `APP_CRASH`. |
| **Candidate** | A possible problem raised by the Detection Agent. It isn't confirmed yet. |
| **Incident** | One run of the agent pipeline for one candidate. It is shown as a card in the AI Agent Console. |
| **Pipeline / steps** | The five incident steps: detection → reasoning → action → escalation → notification. |
| **Verdict** | The Reasoning Agent's conclusion: what happened (e.g. `DUPLICATE_DEBIT`), how confident it is, and what it recommends. |
| **Engine** | Who produced a result: `groq` (the AI) or `rules`/`template` (the deterministic fallback). |
| **Agentic / evidence / rules mode** | The three reasoning layers. See [backend/AGENTS.md](backend/AGENTS.md). |
| **Tools** | Read-only lookup functions the AI can call, in `agents/tools.py`. |
| **Ticket** | A case for bank staff, with the full transaction record (`TKT-1001`, …). |
| **Refund tracker / payment tracker** | The step-by-step timeline the customer and staff see. |
| **Approval level** | `staff` (≤ ₹50,000) or `manager` (> ₹50,000). |
| **Snapshot** | The full current state sent to the UI by `GET /api/snapshot`. |
| **Hub / refresh** | The backend's WebSocket broadcaster. A `refresh` message tells the UI to reload the snapshot. |
| **Generation** | A counter that goes up on every **Reset demo**, so old background tasks know to stop. |
| **Presenter panel** | Hidden controls for whoever is giving the demo (`Ctrl + Shift + P`). |
| **Demo pacing** | Short pauses between steps so the audience can follow (`DEMO_PACING` in `.env`). |
| **Seeded** | Created by the six months of fake history at startup, not by a live demo action. |
