# BookLeaf author portal

Run Wake-BookLeaf.cmd and open http://localhost:8000/author on this PC. Leave port 7860 for internal Gradio testing. The portal shares the monitored FastAPI service and uses the existing published n8n BookLeafIntake01 production webhook.

The portal keeps each manuscript in .mail-state\submissions as the reference plus its extension. portal.sqlite stores the details, stage and response for duplicate protection. These files contain personal data. Restrict access and retention. Uploaded documents are untrusted. File format checks do not scan for malware. The model receives the enquiry message, never the manuscript file. No manuscript review or publication approval is implied.

Find a reference in Airtable Conversations or Sheets Conversations under Message. Manuscript details are included there. The lead is linked by email. Complaint category forces escalation. Other categories use normal message classification. Sales and support tasks follow existing automation. Advice appears on the page. Gmail sends a separate receipt.

For review or check email stages, inspect n8n, Airtable, Slack and Gmail Sent before retrying. Refreshing creates a new submission token. Keep this deployment on loopback. Public deployment needs verified senders, abuse controls, HTTPS, an upload scanning service and a data retention policy.
