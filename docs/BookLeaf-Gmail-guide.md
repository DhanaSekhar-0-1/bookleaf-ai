# BookLeaf Gmail automation

[Open the workflow in local n8n](http://localhost:5678/workflow/BookLeafGmail001)

## Operation

The minute timer calls BookLeaf on 127.0.0.1:8000. The API checks Gmail, selects one eligible message, routes its plain text, records the lead and conversation, creates follow-up tasks, calls Slack for escalations and replies in the original Gmail thread. n8n orchestrates these steps using the existing BookLeaf header credential. Google tokens and the Slack URL remain in the local project.

A Gmail filter automatically adds **BookLeaf-Intake** to matching new publishing enquiries. You can also apply this label manually to a new eligible message. Messages received before activation are excluded. Read and unread inbox messages are eligible. The service does not mark incoming messages read. Removing the intake label before the final eligibility check prevents the reply. Once a message has been claimed, reapplying its label will not rerun it.

- **BookLeaf-Processed** means the reply was submitted to Gmail.
- **BookLeaf-Review** means a safety check, API operation or notification needs attention. Check Sent and Slack before contacting the author. A failed Slack notification can coexist with an already sent acknowledgement.
- For a stalled execution, inspect n8n and the local delivery ledger in `.mail-state/jobs.sqlite`. Keep the ledger private. It stores message IDs, processing states and temporary content during delivery. An interrupted job may need manual review. Never clear the ledger to retry a batch.

The sender check requires Gmail's DMARC pass result. Self mail, automated or list messages, mismatched reply addresses, missing plain text and messages over 4,000 characters are held or excluded. The test run used two specific registered self-message IDs. Customer replies go to the original From address only. No CC, BCC or attachment processing is included.

FAQ answers use the project's approved text. Manuscript enquiries use the local Ollama model. Escalations create a human follow-up task and send a standard acknowledgement. Slack receives the name, address, an excerpt of up to 500 characters and the lead ID. Keep the configured channel private. Review AI responses and open tasks regularly.

## Startup

Keep Ollama, FastAPI and n8n running on this Windows machine. The schedule works while the services and computer are running. Use the project launchers for Ollama and FastAPI and the local n8n installation. Keep n8n bound to loopback. Check [API health](http://127.0.0.1:8000/health) and [n8n readiness](http://127.0.0.1:5678/healthz/readiness). To pause intake, unpublish only the Gmail workflow in n8n.

The accompanying JSON is an import backup, not a standalone Gmail client. It requires the updated BookLeaf API and a Header Auth credential named BookLeaf webhook secret with the X-Webhook-Secret value matching WEBHOOK_SECRET. Do not activate duplicate schedules.

## Live test and activation

The workflow was enabled for new labeled inbox messages on 18 December 2026 at about 01:08 IST. The test used two self-addressed Gmail messages with the subject marker [BOOKLEAF TEST ee082641]. The names represent fictional leads. The corresponding example.com addresses are only CRM identifiers.

| Test name | Verified result |
|---|---|
| Ananya Iyer | Manuscript qualification, Gmail reply in the same thread, Call task and no Slack alert |
| Vikram Joshi | Human escalation, Gmail acknowledgement in the same thread, Follow-up task and one Slack webhook acknowledgement |

Both replies reached the connected inbox. Each test created one Airtable lead, one conversation and one Sheets row. Both original messages received BookLeaf-Processed. Replaying both IDs produced no new work. Dummy tasks remain in Airtable.

The first delivered AI draft incorrectly claimed a manuscript had been received and ended mid-sentence. The escalation response repeated the greeting. Both formats were revised before live activation. The updated local Mistral run asked “What is the intended genre of your manuscript?” The revised bodies were rendered in memory without sending more email. The sender exemption for these two self-test IDs was removed. External sender delivery was not exercised.


## Gmail intake filter

Gmail Settings > Filters and Blocked Addresses contains the label-only filter. It does not archive mail or mark it as read. Edit the filter there to tune its coverage. The rule installed on 18 December 2026 uses this query.

```
{subject:"publishing enquiry" subject:"publishing inquiry" subject:"book publishing" subject:"self publishing" subject:"manuscript submission" subject:"publish my book" subject:"publishing packages" subject:"publishing cost" subject:"publishing fees" subject:"publishing query" subject:"publishing proposal" subject:"publishing assistance" subject:"publishing charges" subject:"publish a book" subject:"manuscript enquiry" subject:"manuscript inquiry" "I want to publish my" "I would like to publish my" "how can I publish my" "interested in publishing my" "I have a manuscript ready" "how much does it cost to publish" "submit my manuscript" "publish my book" "publish my manuscript" "publish my novel" "publish my poetry" "publish my first book"} -from:me -from:noreply -from:no-reply -from:mailer-daemon -subject:"automatic reply" -subject:"out of office" -subject:newsletter -subject:unsubscribe -subject:"delivery status" -subject:"bookleaf test" -subject:internship -subject:"job application" -subject:"call for papers" -subject:"research paper" -subject:"publishing jobs" -subject:webinar -from:newsletter -from:notifications -from:donotreply
```
