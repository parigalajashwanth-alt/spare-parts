# SpareFlow — Predict · Procure · Perform

Intelligent Spare Parts Demand Forecasting, Inventory Risk & Procurement Assistant (**MF03 / Manufacturing & Industry 4.0**).

> **Demo Guardrails:** Uses synthetic data (`data/*.csv`) and mock suppliers only. Never places real purchase orders, never auto-approves orders or substitutes, and never hardcodes API keys or production secrets.

---

## Setup & Run Instructions

### 1. Backend (FastAPI + SQLite)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
- API Docs: `http://127.0.0.1:8000/docs`
- SQLite database `spare_parts.db` is automatically initialized and seeded from `data/*.csv` on startup.

### 2. Frontend (React + Vite + TypeScript)
```bash
cd spareparts-frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 3000
```
- Web App: `http://127.0.0.1:3000/`
- Vite proxies `/api/*` → `http://127.0.0.1:8000/*`.

---

## Optional Environment Variables (Never Commit Keys)

| Variable | Purpose | Default / Fallback |
|---|---|---|
| `GEMINI_API_KEY` | Enables Gemini LLM synthesis in Policy RAG and Message Parser | Automatic **local fallback** (TF-IDF + structured parser) |
| `GEMINI_MODEL` | Gemini model ID when `GEMINI_API_KEY` is set | `gemini-2.0-flash` |
| `SPAREFLOW_SECRET_KEY` | HMAC signing key for session tokens | Ephemeral random runtime secret |
| `SPAREFLOW_DEMO_PASSWORD` | Password used when seeding demo role accounts | `SpareFlowDemo#2026` |
| `GOOGLE_CLIENT_ID` | Google Sign-In OAuth (not configured in demo) | Returns honest `501 not configured` |

---

## Demo Role Accounts

Self-registration (`Create Account`) **always** assigns `Requester` (no approval rights). Approvals are enforced server-side by role:

| Email | Role | Approval Authority |
|---|---|---|
| `viewer@spareflow.example` | `Requester` | None (drafts only) |
| `store@spareflow.example` | `Store Officer` | Orders ≤ ₹10,000 (routine & urgent) |
| `purchase@spareflow.example` | `Purchase Manager` | Orders ₹10,001–₹50,000 |
| `planthead@spareflow.example` | `Plant Head` | Orders > ₹50,000 (and override on smaller non-substitute orders) |
| `engineer@spareflow.example` | `Maintenance Engineer` | Unconfirmed substitutes |
| `maintmgr@spareflow.example` | `Maintenance Manager` | Release reserved stock |
| `admin@spareflow.example` | `Admin` | Manage user permissions only (password in `.env`) |

Default password for demo accounts: `SpareFlowDemo#2026` (hashed in SQLite with PBKDF2-HMAC-SHA256).

Support contact: `support@spareflow.example`

---

## Assumptions
1. **Plant Head Override on Smaller Orders**: In addition to approving orders above ₹50,000, `Plant Head` may approve smaller non-substitute orders (≤ ₹50,000) as a senior escalation override.
2. **Policy v1.0 Incoming Supply Subtraction**: Under Policy v1.0 (`2025-01-01` to `2026-09-30`), `confirmed_incoming` is still subtracted from the 60-day reorder quantity (`60d forecast - usable - confirmed_incoming`) to prevent ordering the same stock twice.

---

## Verification & Docs
- Run evaluation suite (with backend running): `python3 tests/run_evaluation.py`
- See [ARCHITECTURE.md](ARCHITECTURE.md) for system diagram, ML forecasting method, and limitations.
- See [EVALUATION.md](EVALUATION.md) for all 28 test cases with expected vs actual results.
