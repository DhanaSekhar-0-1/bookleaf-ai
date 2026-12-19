# BookLeaf AI Automation

On the configured Windows PC, run `D:\bookleaf_ai\BookLeaf.cmd` for the live dashboard. See [automatic startup and verification](docs/Startup.md) before using individual launchers.

AI-powered lead intake and response pipeline for BookLeaf Publishing.
Built with Python 3.12, FastAPI, N8N, Ollama (Mistral 7B), and Airtable.

## Architecture

```
Incoming message (Webhook / Gmail / Form)
        │
        ▼
  FastAPI /webhook/incoming
        │
        ├─► Airtable upsert (lead record)
        │
        ├─► Intent Router
        │     ├─ Keyword FAQ   → instant answer (no model)
        │     ├─ Semantic      → all-MiniLM-L6-v2 (local)
        │     └─ LLM fallback  → Mistral 7B via Ollama
        │
        ├─► Branch: FAQ / LeadQualify / Escalate / Unknown
        │
        ├─► Log conversation → Airtable
        ├─► Sync lead        → Google Sheets
        └─► Notify           → Slack / Gmail (on escalation)
```

## Local operation

Set a random WEBHOOK_SECRET in .env. All webhook requests require the
X-Webhook-Secret header with that value. Store it in an n8n Header Auth
credential. Gradio sends it server-side. Keep Gradio local and trusted.
The shared secret authenticates integrations. Each integration must verify
the sender before passing an email for conversation retrieval.

The Google authorization command requests fresh consent and replaces the
saved token on success. Starting the API does not write to Sheets.
Sheets stores one initial lead row per email. Existing rows stay unchanged.
Use Airtable for current status. Local Gradio submissions use live services.

## Quick Start

### 1. Clone and setup

```bash
git clone <repo-url>
cd bookleaf_ai_automation
bash scripts/setup.sh
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — add AIRTABLE_API_KEY and AIRTABLE_BASE_ID at minimum
```
on GCP project named dhanamanuscript having bookleaf-ai as OAuth 2.0 Client ID
on Googlecloud

### 3. Start services

```bash
# Start N8N
cmd: n8n start

# install dependenceis
ps: pip install -r requirements.txt

# connect with google api 
ps: python -m scripts.health_check --auth-gmail

it will take to browser and make a request then developer(me) give privilages to access and
generate token.json file and place on root folder

# run fast api & grade ui with support of setup_windows.psl
go to root folder
powershell: .\start_pipeline.ps1
powershell: .\start_ui.ps1

# Check everything is healthy
python scripts/health_check.py
```

### 4. Run the pipeline

```bash
# Terminal 1 — FastAPI webhook server
source .venv/bin/activate
uvicorn workflows.intake_pipeline:app --reload

# Terminal 2 — Gradio test UI
python ui/app.py
```

Open **http://localhost:7860** to test the chatbot.
Open **http://localhost:5678** for the N8N workflow canvas.

## Airtable Setup

1. Create a free account at airtable.com
2. Create a new Base
3. Create three tables using the schema in `database/airtable_schema.json`:
   - **Leads** — lead records
   - **Conversations** — every AI interaction
   - **Tasks** — escalation follow-ups
4. Get your API key: airtable.com/account → Developer Hub → Personal Access Tokens
5. Get your Base ID: it's in the URL when you open your base (`appXXXXXXXXXXXXXX`)

## Running Tests

```bash
pytest tests/ -v
```

No external services needed — all network calls are mocked.

## Project Structure

```
bookleaf_ai_automation/
├── config/           — settings loaded from .env
├── ai/               — Ollama client, prompt templates, embeddings/routing
├── workflows/        — FastAPI app (intake pipeline, routing logic)
├── integrations/     — Airtable, Gmail, Sheets, Slack clients
├── database/         — Python dataclasses + Airtable JSON schema
├── ui/               — Gradio test interface
├── tests/            — pytest test suite (fully mocked)
├── scripts/          — setup.sh, health_check.py, pull_models.sh
├── docs/             — handover docs for non-technical stakeholders
└── requirements.txt
```

## Swapping the AI Model

Change `OLLAMA_MODEL` in `.env`:
- `mistral:7b-instruct` — default, best quality
- `phi3:mini` — faster, lower RAM
- `llama3:8b` — alternative, slightly larger

No code changes needed.
On this Windows workstation, run .\start_ollama.ps1 before starting the pipeline if Ollama is stopped. It selects the existing D:\.ollama\models library for that process.
