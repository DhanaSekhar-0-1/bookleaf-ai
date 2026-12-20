# BookLeaf AI | Author portal and publishing automation

**[Watch the project walkthrough on Loom](https://www.loom.com/share/46a0e4affb874da5b84784dea6728dcd)**

For HR and hiring teams, the video is the easiest way to review the project without installing any software. You can also [view the workflow diagram](docs/BookLeaf-Workflow.png).

## What happens when an author gets in touch?

BookLeaf AI helps a publishing team handle manuscript submissions and email enquiries. It answers routine questions, records each enquiry in Airtable and assigns follow-up work to the team.

| Author request | How BookLeaf handles it |
| --- | --- |
| “I’d like to publish my manuscript.” | The portal validates the upload and stores the file locally. A one-time reference lets the workflow process the submission and arrange a sales follow-up. |
| “How does publishing work?” | The system looks for a matching FAQ and returns a saved answer when available. |
| “I need help with an existing issue.” | The system acknowledges the enquiry and creates a support follow-up. |

Every morning at 9 AM IST, a Slack digest shows the team which tasks are still open. Google Sheets provides a separate reporting view.

## Technical overview

FastAPI handles routing and records. Three n8n workflows manage portal intake, Gmail and scheduled reminders. MiniLM matches questions to saved answers, and Mistral 7B runs locally through Ollama for lead qualification and fallback replies.

[Windows setup](#windows-setup) · [Start and stop](#start-and-stop) · [Three n8n workflows](#three-n8n-workflows) · [Run all 88 tests](#run-all-88-tests) · [Code map](#code-map)

## Architecture

[Interactive workflow diagram](docs/BookLeaf-Workflow.html) · [Recording guide](docs/BookLeaf-Recording.html) · [Full-size preview](docs/BookLeaf-Workflow.png)

![BookLeaf workflow from author portal, email and web inputs through routing to responses, records and alerts](docs/BookLeaf-Workflow.png)

GitHub displays the preview above. To run the interactive version, open `docs/BookLeaf-Workflow.html` in a browser after cloning or downloading the repository. The [recording guide](docs/BookLeaf-Recording.html) also embeds the diagram. Keep both HTML files in the same folder.

Choose **Gmail → Escalate**, **Gradio → FAQ** or **Author portal → LeadQualify**, then select **Trace this enquiry**. The simulation works offline without creating records or sending notifications. The linked live applications require the local services.


```mermaid
flowchart TD
    Author["Author portal · /author"] -->|Validate and store| Files[("Local manuscript and reference")]
    Author -->|Reference and contact fields| W1["n8n 1 · Lead intake"]
    W1 -->|POST /webhook/n8n| API["FastAPI · 8000"]
    UI["Gradio · 7860"] -->|POST /webhook/incoming| API
    W2["n8n 2 · Every minute"] -->|Mail operations| Mail["Python Gmail adapter"]
    Mail <-->|Label check and threaded reply| Gmail["Gmail"]
    Mail --> API
    API --> Router{"Intent routing"}
    Router -->|Saved FAQ| Fixed["Saved answer"]
    Router -->|Escalation| Support["Acknowledgement and follow-up"]
    Router -->|Qualification or fallback| AI["Ollama · Mistral 7B"]
    Mini["MiniLM semantic matching"] --> Router
    Fixed --> CRM[("Airtable")]
    Support --> CRM
    AI --> CRM
    CRM --> Reporter["Background reporting worker"]
    Reporter --> Sheets["Google Sheets"]
    API -->|Team notifications| Slack["Slack"]
    W3["n8n 3 · 09:00 IST"] -->|POST /automation/reminders| Digest["Python reminder service"]
    CRM -->|Open tasks| Digest
    Digest --> Slack
    Author -->|Receipt after processing| Gmail
```

The portal and Gradio share a backend but take different paths. The portal passes a one-time reference through Workflow 1 and displays the returned answer. Gradio calls FastAPI directly. The three n8n workflows run independently. No separate n8n AI Agent workflow is required.

## Start and stop

On the configured PC, open **Command Prompt** and run one of these commands.

| Command | Purpose |
| --- | --- |
| `D:\bookleaf_ai\Wake-BookLeaf.cmd` | Start the monitor and dashboard, warm Mistral for 15 minutes and request Chrome to open the portal once ready |
| `D:\bookleaf_ai\BookLeaf.cmd` | Start or reuse the monitor and open the live dashboard |
| `D:\bookleaf_ai\BookLeaf.cmd --status` | Print a single health report without starting anything |
| `D:\bookleaf_ai\BookLeaf-Demo.cmd` | Preview a sample webhook enquiry without submitting it |
| `D:\bookleaf_ai\BookLeaf-Demo.cmd send` | Submit a real demo FAQ through Workflow 1 and write CRM records |

Wait for active jobs to finish. To stop the monitor, dashboard, n8n, API, Gradio and local Ollama processes, run this in **Administrator PowerShell**. This also affects other clients using the same Ollama instance. The boot task stays enabled.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\bookleaf_ai\Stop-BookLeaf.ps1"
```

| Local endpoint | What to check |
| --- | --- |
| [Author portal](http://localhost:8000/author) | Author form, upload and receipt |
| [Internal Gradio](http://localhost:7860/) | Enquiry testing and response timings |
| [API health](http://127.0.0.1:8000/health) · [API docs](http://127.0.0.1:8000/docs) | Airtable and Ollama connectivity, request schemas |
| [n8n editor](http://localhost:5678/) · [Readiness](http://127.0.0.1:5678/healthz/readiness) | Published workflows and server readiness |
| [Installed models](http://127.0.0.1:11434/api/tags) · [Loaded models](http://127.0.0.1:11434/api/ps) | Model availability versus current memory usage |

On the original workstation, Task Scheduler runs **BookLeaf Startup** at boot. **BookLeaf Health** opens the dashboard at sign-in. Closing the dashboard leaves the monitor running. It checks listeners every 10 seconds and waits at least a minute between launch attempts. The dashboard refreshes about every 20 seconds. An active workflow means it is published and n8n is ready. A dash means there is no retained execution result. Check delivery separately.

## Windows setup

### 1. Install the local services

Use Windows, Git, Python 3.12, Node.js with npm, Ollama and Chrome. The tested n8n release is 2.16.1. Use a Node.js version supported by that release. These PowerShell commands assume a **new** checkout at `D:\bookleaf_ai`. Skip cloning on the existing machine.

```powershell
git clone https://github.com/DhanaSekhar-0-1/bookleaf-ai.git D:\bookleaf_ai
Set-Location D:\bookleaf_ai
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt "huggingface-hub==0.36.2" "transformers==4.57.6"
& $py -m pip check
npm.cmd install -g n8n@2.16.1
```

Start Ollama first. If the desktop app is already serving requests, skip `ollama serve`. Otherwise run it in a separate terminal. Download the model and cache the embedding model while online.

```powershell
ollama pull mistral:7b-instruct
ollama list
& $py -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"
```

The monitor expects Node under Program Files, npm's global n8n under `%APPDATA%\npm`, Ollama under `%LOCALAPPDATA%\Programs\Ollama` and the project venv under `.venv`. Check [the monitor](scripts/bookleaf_watch.py) if paths differ. The existing host uses `D:\.ollama\models` when the Mistral manifest is present. Changing the model requires updating the warm-up command and dashboard check as well as `.env`.

### 2. Configure the environment

Create `.env` in the project root. Replace placeholders locally. Do not overwrite a working configuration. The two Airtable settings are required at import time. Use a strong random webhook secret and the same value in n8n.

```dotenv
AIRTABLE_API_KEY=replace_with_scoped_personal_access_token
AIRTABLE_BASE_ID=replace_with_base_id
AIRTABLE_LEADS_TABLE=Leads
AIRTABLE_CONVERSATIONS_TABLE=Conversations
AIRTABLE_TASKS_TABLE=Tasks
WEBHOOK_SECRET=replace_with_random_secret
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=mistral:7b-instruct
GMAIL_CREDENTIALS_PATH=credentials.json
GMAIL_TOKEN_PATH=token.json
GMAIL_SENDER_ADDRESS=replace_with_connected_mailbox
SHEETS_SPREADSHEET_ID=
SLACK_WEBHOOK_URL=
```

Leave Sheets and Slack blank until their destinations are configured. Without Slack, alerts cannot be delivered. Without Google authorization, email receipts and Gmail automation cannot operate. Keep all service listeners on loopback.

### 3. Connect the data stores and notification services

1. **Airtable.** Recreate or connect the [three linked tables](docs/airtable_schema.md). Use the [schema snapshot](database/airtable_schema.json) for field types and linked records. Grant the integration read/write access to the intended base. Confirm `ModelUsed`, `LatencyMs` and `TotalProcessingMs` exist in Conversations and `Owner`, `task_type` and `DueDate` exist in Tasks.
2. **Google.** Enable the Gmail and Sheets APIs for a desktop OAuth client. Save its JSON as `credentials.json`. If the consent screen is in testing, add the connected account as a test user. From the project root run `.\.venv\Scripts\python.exe -m scripts.health_check --auth-gmail` and finish consent. Keep `token.json` private.
3. **Sheets.** The configured installation uses Dashboard, Leads, Conversations, Tasks and Escalations. The [reporter](integrations/reporting.py) depends on the matching `.mail-state\reporting.sqlite` ledger and the tab IDs in [sheet_layout.py](integrations/sheet_layout.py). Restore the matching ledger privately when migrating the existing deployment. **A fresh workbook needs a separate initial migration.** The original installer checks a particular historical backup and record counts. It cannot initialize arbitrary workbooks. Leave the spreadsheet ID blank until the workbook and ledger are ready. Back up the workbook before enabling sync.
4. **Slack.** Create an incoming webhook for a private team channel. Set `SLACK_WEBHOOK_URL` locally. The owner labels are team names, not Slack account mentions. Notifications can include author contact details and message excerpts.

### 4. Configure n8n and Windows startup

Start n8n locally for the first configuration using PowerShell.

```powershell
$env:N8N_LISTEN_ADDRESS = "127.0.0.1"
$env:N8N_HOST = "localhost"
n8n.cmd start
```

Open the editor and set up its owner account. Create a **Header Auth** credential named **BookLeaf webhook secret** with header `X-Webhook-Secret` and the value of `WEBHOOK_SECRET`. Import the three JSON files below only when absent. Bind the credential to the webhook and protected HTTP Request nodes. Verify the loopback URLs, schedules and time zone before publishing. If import changes workflow IDs, update `REQUIRED` in [bookleaf_watch.py](scripts/bookleaf_watch.py). Avoid duplicate schedules.

On this installation the monitor reads `%USERPROFILE%\.n8n\database.sqlite` in read-only mode. Use the same Windows user for n8n and the monitor. A cloned repository does not install the Windows task or shortcut. For unattended operation, configure **BookLeaf Startup** in Task Scheduler at startup with the project venv's `python.exe`, arguments `-B scripts\bookleaf_watch.py --watch` and working directory `D:\bookleaf_ai`. Allow it to run indefinitely and prevent simultaneous instances. Put a shortcut to `BookLeaf.cmd` in `shell:startup` for sign-in. See [startup verification](docs/Startup.md).

## Three n8n workflows

### 1. Lead intake

[Import JSON](docs/BookLeaf-n8n.json) · [Local workflow](http://localhost:5678/workflow/BookLeafIntake01) · [Webhook guide](docs/BookLeaf-n8n-guide.md)

**Trigger:** authenticated `POST http://127.0.0.1:5678/webhook/bookleaf-intake`. The webhook forwards name, email, optional phone and message to `/webhook/n8n` and returns the backend response. A trusted server must verify the sender before submitting an email that can retrieve CRM history. Keep the header secret out of browser code.

The [author portal](docs/Author-Portal.md) accepts a title, genre, language, manuscript stage, optional word count and budget, category, message and consent. PDF, DOCX and UTF-8 TXT uploads are optional, up to 10 MB. Files stay under `.mail-state\submissions`. Only the enquiry is used for AI processing. Search Conversations by the `BL-` reference for the submitted details. The portal shows the response and sends a separate Gmail receipt. A receipt does not imply editorial approval.

### 2. Gmail intake and replies

[Import JSON](docs/BookLeaf-Gmail.json) · [Local workflow](http://localhost:5678/workflow/BookLeafGmail001) · [Filter and safety guide](docs/BookLeaf-Gmail-guide.md)

**Trigger:** every minute. The workflow polls eligible inbox messages, verifies the sender, prepares a reply, handles team notifications and replies in the original thread. One eligible message is selected per poll. Self-mail and automated replies are excluded from normal processing.

With the workflow unpublished and Google authorized, initialize the labels and activation time on a new deployment.

```powershell
.\.venv\Scripts\python.exe -c "from workflows.mail_automation import initialize; initialize()"
```

Create the Gmail label-only filter using the query in the guide. Review the intake label before enabling real replies. A fresh ledger is fixture-only. **The following one-time command enables live mail processing** for eligible messages received since initialization. Run it only for the intended mailbox, then publish the workflow.

```powershell
.\.venv\Scripts\python.exe -c "from workflows.mail_automation import db; c=db(); c.execute('INSERT OR REPLACE INTO config(key,value) VALUES (?,?)',('live','1')); c.close()"
```

`BookLeaf-Intake` marks eligible mail. `BookLeaf-Processed` records submission to Gmail. `BookLeaf-Review` requires inspection. Check Sent and Slack before retrying. Unpublish the Gmail workflow to pause replies. Never clear the jobs ledger to force resends.

### 3. Daily Slack reminders

[Import JSON](docs/BookLeaf-Reminders.json) · [Local workflow](http://localhost:5678/workflow/BookLeafRemind01)

**Trigger:** daily at 09:00 Asia/Kolkata. Open Call and Follow-up tasks due before 09:00 are overdue. Tasks due from 09:00 today up to, but excluding, 09:00 tomorrow are upcoming. The backend skips completed tasks and empty digests and guards against duplicate daily sends. The normal manual branch previews counts. An explicitly armed test fixture can send a test digest. Keep the PC awake, online and running at the scheduled time.

## Routing and records

| Intent | Response | CRM action |
| --- | --- | --- |
| FAQ | Saved answer when available, otherwise a generated response | Contacted, no new task |
| LeadQualify | Mistral asks about the project | Qualified, Sales Team call by 23:59 IST tomorrow |
| Escalate | Standard acknowledgement | Escalated, Customer Support Team follow-up by 23:59 IST today |
| Unknown | Generated guidance or a safe fallback | Contacted, no new task |

The router checks escalation keywords, saved FAQ keywords, MiniLM similarity and then LLM classification. The portal's Complaint category forces escalation. The reporting worker preserves higher-priority statuses and synchronizes records asynchronously. Multiple submissions with the same email can update one lead and create separate conversations.

| Field | Interpretation |
| --- | --- |
| `ModelUsed` | Reply model or source, including saved answers and fallbacks |
| `LatencyMs` | Reply generation time in milliseconds. A fixed answer can show zero even when classification took time |
| `TotalProcessingMs` | Backend time through conversation storage. Excludes writing the timing value, later email delivery and Sheets synchronization |

Historical rows can lack totals or carry an older configured-model label. Sheets projects the records from Airtable. Look for the owner in Tasks column D and the response metrics in Conversations columns F, G and L.

## Run all 88 tests

Use PowerShell from the original project directory. The test suite uses pytest and local substitutes for external services. The strict command promotes warnings to errors. It does not start the production workflows.

```powershell
Set-Location D:\bookleaf_ai
$env:HF_HUB_OFFLINE = "1"
$env:PYTHONUTF8 = "1"
& .\.venv\Scripts\python.exe -B -m pytest tests -q -W error -p no:cacheprovider -o log_cli=false --tb=short
```

Expected result for this revision: **88 passed**. For a test-only checkout, set dummy values for `AIRTABLE_API_KEY` and `AIRTABLE_BASE_ID` in the test shell if `.env` is absent. Do not start the live services with dummy credentials.

```powershell
# List every collected case
.\.venv\Scripts\python.exe -m pytest tests --collect-only -q
# Show individual results for the portal and ownership flows
.\.venv\Scripts\python.exe -m pytest tests/test_portal.py tests/test_reporting.py -v -W error
# Run a single dashboard failure scenario
.\.venv\Scripts\python.exe -m pytest tests/test_startup.py::test_author_down_api_up -v
```

| Test modules | Coverage |
| --- | --- |
| [AI](tests/test_ai.py) · [Metrics](tests/test_metrics.py) | Routing, prompts, model labels and timing |
| [Portal](tests/test_portal.py) · [Webhook](tests/test_webhook.py) | Form validation, uploads, duplicate protection, authentication and API responses |
| [Integrations](tests/test_integrations.py) · [Reporting](tests/test_reporting.py) | CRM fields, status transitions, team owners and spreadsheet output |
| [Mail](tests/test_mail_automation.py) · [Reminders](tests/test_reminders.py) | Sender checks, safe replies, digest windows and duplicate suppression |
| [Task dates](tests/test_task_dates.py) · [Startup](tests/test_startup.py) | IST deadlines, health checks and workflow availability |

**Live verification is separate.** A portal submission can create real records, email a receipt and notify Slack. Use a mailbox you control. Submit a demo titled *The Last Ferry to Panaji* with the message “I have a manuscript ready”. Match its reference in the receipt and Conversations, then verify the Qualified lead and Sales Team task after reporting refreshes. Use the [recording guide](docs/BookLeaf-Recording.html) for more samples.

## Troubleshooting and maintenance

| Symptom | First checks |
| --- | --- |
| Portal unavailable but API healthy | Check `/author` and [the form](ui/author.html). The dashboard checks the form separately |
| Webhook rejected | Verify the production webhook URL, published state and matching header credentials |
| Mistral missing or slow | Compare `ollama list` and `ollama ps`. Check model paths, first-load time and available memory |
| Gmail not responding | Check authorization, intake label, activation cutoff, live mode and the Review label |
| Sheets stale | Inspect `.mail-state\startup\8000.log`, workbook access, managed headers, tab IDs and reporting ledger |
| No Slack digest | Check timezone, open tasks, webhook delivery and the daily ledger before attempting another send |

The [monitor](scripts/bookleaf_watch.py) writes `watch.log`, port logs, a heartbeat and `dashboard.txt` under `.mail-state\startup`. Keep credentials, OAuth tokens, n8n credentials, manuscripts, logs and delivery ledgers out of Git. Back up private state separately before migration. Treat uploads as untrusted. The portal is intended for local use. Before public deployment, add HTTPS, identity verification, abuse controls, upload scanning and a retention policy.

## Code map

- [workflows](workflows) contains the FastAPI pipeline, portal, routing, mail jobs and reminder dispatch.
- [ai](ai) contains the Ollama client, embedding router and prompt templates.
- [integrations](integrations) contains Airtable, Gmail, Slack and Sheets adapters and reporting.
- [database](database) contains record models and the Airtable schema.
- [ui](ui) contains the author page and internal Gradio app.
- [config](config) loads environment settings. [scripts](scripts) contains local utilities and monitoring.
- [docs](docs) contains workflow exports and operating guides. [tests](tests) contains the regression suite.
