# BookLeaf workflow guide

Use this guide to choose an entry point, trace a submission and diagnose a missing result. [Windows setup](../README.md#windows-setup) covers credentials, local services and first-time configuration.

| Workflow | Trigger | How to observe it |
| --- | --- | --- |
| [Lead intake](BookLeaf-n8n.json) | Production webhook | Portal receipt or webhook JSON, then Airtable |
| [Gmail intake and replies](BookLeaf-Gmail.json) | Every minute | Gmail labels, original thread and Sent |
| [Daily Slack reminders](BookLeaf-Reminders.json) | 09:00 Asia/Kolkata | Preview counts, then scheduled Slack digest |

These are independent workflows. n8n coordinates requests and schedules. [FastAPI](../workflows/intake_pipeline.py) runs the business logic. The local model runs through Ollama. Gradio sends requests directly to FastAPI, so a Gradio test does not validate Workflow 1.

## Before publishing

1. Run `D:\bookleaf_ai\BookLeaf.cmd --status` on the configured PC. Check API, portal, Ollama and n8n. Use [startup instructions](Startup.md) for recovery.
2. Open the [local n8n editor](http://localhost:5678). Import each linked JSON only if the workflow is missing. Check existing published versions before enabling schedules.
3. Bind the **BookLeaf webhook secret** Header Auth credential to the protected nodes. Its header is `X-Webhook-Secret` and its value must match the backend's `WEBHOOK_SECRET`. Keep the value out of browser code, screenshots and exported files.
4. Check the HTTP nodes can reach `http://127.0.0.1:8000` from n8n. These exports assume a shared Windows host. A container has its own loopback interface.
5. Publish once per workflow. If IDs changed during import, update the monitor's REQUIRED mapping. An active flag alone does not establish delivery.

## 1. Lead intake

[Open locally](http://localhost:5678/workflow/BookLeafIntake01) · [Webhook details](BookLeaf-n8n-guide.md) · [Portal guide](Author-Portal.md)

- **BookLeaf intake** receives an authenticated POST at `/webhook/bookleaf-intake` on port 5678. Trusted clients supply name, email, message and optional phone.
- **Classify and record** forwards the request to `POST /webhook/n8n`. Portal requests carry a one-time reference. The backend retrieves the saved enquiry locally and records the book details alongside the message.
- **Return pipeline result** passes back the HTTP status and response. The portal shows the automated reply and reference and separately requests a Gmail receipt. Workflow 2 is not required to send that receipt.

For a live test, open the [author portal](http://localhost:8000/author), use a mailbox you control and enter “I have a manuscript ready”. Search for the BL reference in Conversations, then follow the linked lead to its sales task. Live tests can send Slack alerts, send email and create persistent records.

## 2. Gmail intake and replies

[Open locally](http://localhost:5678/workflow/BookLeafGmail001) · [Gmail filter and eligibility rules](BookLeaf-Gmail-guide.md)

| Backend operation | Action |
| --- | --- |
| `POST /automation/mail/poll` | Find an eligible inbox message with BookLeaf-Intake after the activation cutoff |
| `POST /automation/mail/prepare` | Claim the message ID, verify sender, classify and prepare the reply |
| `POST /automation/mail/notify` | Notify Sales for a qualified call or Customer Support for escalation when applicable |
| `POST /automation/mail/reply` | Send in the original thread and update labels |

Test from a second controlled mailbox with subject “Book publishing enquiry” and body “Do you provide an ISBN?”. Check the intake label, allow time for polling and processing, then check the actual thread. **BookLeaf-Processed** indicates submission to Gmail. **BookLeaf-Review** requires inspection. A Slack failure can coexist with a sent reply. Check Sent before manually answering.

Unpublish this workflow to pause automatic replies. Preserve `.mail-state/jobs.sqlite` so previously claimed mail stays identifiable. Check authorization, activation cutoff, live mode and label filters before assuming a poll failed.

## 3. Daily Slack reminders

[Open locally](http://localhost:5678/workflow/BookLeafRemind01) · [Reminder logic](../workflows/reminders.py)

The daily trigger and manual preview call `POST /automation/reminders` with different modes. The service selects Todo and In Progress tasks of type Call or Follow-up.

| Deadline in IST | At today's 09:00 run |
| --- | --- |
| Before today at 09:00 | Overdue |
| Today at 09:00 through tomorrow at 08:59:59, including fractional seconds | Upcoming |
| Exactly tomorrow at 09:00 or later | Outside this run |

The scheduled branch sends one combined digest when tasks match. The ordinary manual preview returns counts. An explicitly armed test fixture can send a simulation. Keep the host awake for the scheduled run. Inspect the Slack channel and reminder ledger before retrying an uncertain delivery.

## Expected outcomes and troubleshooting

| Example enquiry | Expected route | Follow-up |
| --- | --- | --- |
| How much does publishing cost? | FAQ | Saved response, no task |
| I have a manuscript ready | LeadQualify | Sales Team call by 23:59 IST tomorrow |
| [DEMO] I need a refund | Escalate | Customer Support Team follow-up by 23:59 IST today |
| Can a cloud play chess? | Usually Unknown | Generated response, no task |

Model classification may vary. Escalation keywords have priority and the portal Complaint category forces escalation. Check [routing.py](../workflows/routing.py) for exact rules.

- **No execution in n8n:** confirm the input channel and production URL. Successful execution details may not be retained.
- **Lead exists but owner is missing:** check the linked task, its type and the Owner field in the [Airtable schema](airtable_schema.md).
- **Sheets appears stale:** wait for the reporting worker. Check the last refresh and errors in `.mail-state/startup/8000.log`. Repeating an enquiry can duplicate side effects.
- **Need a repeatable check without live delivery?** Run the [88 automated tests](../README.md#run-all-88-tests).
