# SignalOps — Zero-Touch Enterprise Account Intelligence & CRM Routing

**SignalOps** is an end-to-end RevOps automation engine and governance control plane built with **FastAPI (Python)** and **Next.js (TypeScript / Tailwind CSS)**. It turns blank CRM companies and inbound web leads into citation-verified, deterministically scored enterprise accounts—automatically patching structured fields back into **HubSpot CRM** and alerting **Slack** only when an account clears the active Tier-1 threshold.

![SignalOps Architecture](docs/architecture.jpg)

---

## Why SignalOps

Enterprise RevOps and Presales teams typically spend **4–6 hours** manually stitching together SEC 10-K filings, C-suite hiring announcements, and cloud/legacy job signals into static documents that never update the CRM. Meanwhile, inbound web forms mix Fortune 500 executives with personal/student emails that dilute AE speed-to-lead SLAs.

SignalOps closes the full operational loop:
- **Zero-Touch HubSpot Auto-Watcher:** Polls HubSpot CRM every 20 seconds for newly added blank companies (`revops_last_enriched_at = NULL`, `domain` present), enriches them autonomously, and `PATCH`es structured scores, tiers, plays, and AE openers directly onto the existing Company ID (zero duplicates).
- **Inbound Webhook + `<2s` Non-ICP Fast Gate (`POST /api/webhooks/inbound`):** Free/personal domains (`gmail.com`, `yahoo.com`, `.edu`, etc.) and student/intern titles bypass all SEC/Tavily/LLM calls, route directly to `Automated Marketing Nurture` at `$0.00` API cost, and never ping Slack.
- **Multi-Source Parallel Collection (`asyncio.gather`):** Concurrently fetches full-year US-GAAP revenue & clickable 10-K/8-K links from **SEC EDGAR** alongside 4 disambiguated semantic **Tavily** queries (Executive/AI triggers, Google Cloud footprint, Enterprise AI deployments, Legacy/SAP/Mainframe signals).
- **Strict Anti-Hallucination & Temporal Guardrails:**
  - **URL Citation Guardrail:** Every signal URL is verified character-for-character against collected SEC/Tavily URLs; hallucinated links are dropped and tracked in telemetry.
  - **Temporal Freshness Guardrail:** Deterministically drops stale executive triggers (`> 365 days`) and outdated web signals using explicit publication dates and URL-embedded dates.
  - **Signal-Locked AE Copy:** Runs 2-stage synthesis with explicit forbidden-topic regex enforcement (never pitches legacy/mainframe modernization if `0` legacy signals were cited; never pitches Google Cloud co-sell if `0` GCP signals were cited).
- **Deterministic 4×25 Scoring & `$0` Governance Control Plane:** Pure-Python, auditable `0–100` scoring (`Revenue ICP`, `Legacy Debt & Brownfield Complexity`, `GCP Cloud & AI`, `Buying Window & Exec`). Adjust Tier-1 cutoffs and pillar weights live in the UI to simulate Slack alert noise deltas in `<20ms` (`0` LLM calls, `$0` cost) and selectively `PATCH` only changed HubSpot records.

---

## Tech Stack

| Layer | Stack |
| :--- | :--- |
| **Backend API & Automation** | Python 3.11+, FastAPI, `httpx` (async), Pydantic v2, `aiosqlite`, `google-genai`, `pytest` |
| **Frontend Console** | Next.js (App Router), TypeScript, Tailwind CSS (editorial light-mode `#FAFAF8` workspace) |
| **External Integrations** | SEC EDGAR (free US Govt API), Tavily Web Search, Google Gemini (`gemini-3.5-flash-lite` + automatic 503 failover), HubSpot CRM v3/v4, Slack Block Kit Incoming Webhooks |

---

## Quickstart (Bring Your Own Credentials)

> **Safe Dry-Run Mode:** HubSpot and Slack credentials are optional. If `HUBSPOT_ACCESS_TOKEN` or `SLACK_WEBHOOK_URL` are left blank, SignalOps runs cleanly in `dry_run` mode and shows the exact payloads that would be sent.

### 1. Clone & Configure Backend

```bash
git clone <your-repo-url> signalops-revops
cd signalops-revops

# Copy environment template and add your keys
cp backend/.env.example backend/.env
```

Edit `backend/.env` with your credentials:

| Variable | Required | Description |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | Yes | Google Gemini API key ([Google AI Studio](https://aistudio.google.com/apikey)) |
| `TAVILY_API_KEY` | Yes | Tavily Search API key ([tavily.com](https://app.tavily.com/)) |
| `SEC_USER_AGENT` | Yes | Descriptive User-Agent with contact email (required by SEC EDGAR, no key needed) |
| `HUBSPOT_ACCESS_TOKEN` | Optional | HubSpot Private App token (leave blank for `dry_run`) |
| `HUBSPOT_PORTAL_ID` | Optional | Numeric HubSpot Portal ID for clickable CRM record links |
| `HUBSPOT_APP_BASE_URL` | Optional | `https://app.hubspot.com` (or `https://app-na2.hubspot.com` / `https://app-eu1.hubspot.com`) |
| `SLACK_WEBHOOK_URL` | Optional | Slack Incoming Webhook URL for Tier-1 Block Kit alerts (leave blank for `dry_run`) |
| `CORS_ORIGINS` | Optional | Comma-separated allowed frontend origins (default `http://localhost:3000,http://127.0.0.1:3000`) |

#### Required HubSpot Private App Scopes (if enabling live CRM sync)
- `crm.objects.companies.read`, `crm.objects.companies.write`
- `crm.objects.contacts.read`, `crm.objects.contacts.write`
- `crm.schemas.companies.read`, `crm.schemas.companies.write` *(only needed once for bootstrap)*
- `crm.schemas.contacts.read`, `crm.schemas.contacts.write` *(only needed once for bootstrap)*

### 2. Install Backend Dependencies & Bootstrap HubSpot Properties

```bash
cd backend
python -m venv .venv

# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# (Optional — only if HUBSPOT_ACCESS_TOKEN is configured)
# Idempotently creates 6 Company + 2 Contact custom revops_* properties in HubSpot:
python scripts/bootstrap_hubspot.py

# Start FastAPI server (http://localhost:8000)
uvicorn main:app --reload --port 8000
```

### 3. Configure & Start Frontend

Open a second terminal:

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open **`http://localhost:3000`**. On first launch with an empty SQLite database, SignalOps auto-hydrates a sanitized 9-account Fortune 500 demo queue (`backend/data/demo_seed_snapshot.json`) at `$0` API cost so you can explore the console and Routing Policy simulator immediately.

---

## Running Tests

```bash
# Run deterministic unit tests (0 API keys required)
pytest backend/tests/test_signalops.py -k "not live" -v

# Run full suite including live SEC + Tavily + Gemini E2E check (requires backend/.env keys)
pytest backend/tests/test_signalops.py -v
```

---

## Key API Endpoints

| Endpoint | Description |
| :--- | :--- |
| `GET /api/health` | Live connectivity & mode status for SEC EDGAR, Tavily, Gemini, HubSpot, and Slack |
| `POST /api/analyze/account` | Enrich, score, and sync a single target account or inbound lead |
| `POST /api/webhooks/inbound` | Standard JSON webhook receiver for web forms / marketing automation |
| `POST /api/analyze/batch` | Enrich up to 10 accounts via JSON array or CSV upload (`asyncio.Semaphore(3)`) |
| `GET /api/runs` / `DELETE /api/runs/{id}` | Deduplicated account queue, aggregate ROI telemetry, and record cleanup |
| `GET /api/policy` | Fetch active 4×25 deterministic scoring weights & Tier-1 / Tier-2 cutoffs |
| `POST /api/policy/preview` | Pure-Python `<20ms` `$0` dry-run simulation of queue shifts and Slack noise delta |
| `POST /api/policy/apply` | Persist updated policy and selectively `PATCH` only affected HubSpot records |
| `GET /api/automation/status` | Live HubSpot Auto-Watcher state, poll interval, and recent event log |
| `POST /api/automation/watcher` | Pause/resume the HubSpot Auto-Watcher or adjust poll interval |

---

## Deployment (Render + Vercel)

- **Backend ([render.yaml](render.yaml)):** Connect your fork to Render as a Web Service (`Root Directory: backend`, `Build Command: pip install -r requirements.txt`, `Start Command: uvicorn main:app --host 0.0.0.0 --port $PORT`, `PYTHON_VERSION=3.13.2`), then add your environment variables from `backend/.env.example`.
- **Frontend ([vercel.json](vercel.json)):** Connect your fork to Vercel (`Root Directory: frontend`), set `NEXT_PUBLIC_API_URL` to your deployed Render URL, and add your Vercel URL to `CORS_ORIGINS` on Render.

---

## License

MIT — see [LICENSE](LICENSE).
