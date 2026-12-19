# BookLeaf lead intake in n8n

[Open the published local workflow](http://localhost:5678/workflow/BookLeafIntake01)

Send a JSON POST to `http://127.0.0.1:5678/webhook/bookleaf-intake`. Set `Content-Type` to `application/json` and supply `X-Webhook-Secret` from the project WEBHOOK_SECRET setting. Use a trusted server to send requests. Never put this secret in browser code. The caller must verify the sender before submitting their email because the API looks up prior conversations by email. Keep both services on loopback.

The workflow accepts name, email, message and optional phone. It sets the source to Webhook. The authenticated HTTP Request node forwards the lead to `http://127.0.0.1:8000/webhook/n8n`. The final node returns the API status code and JSON response, including intent, response, lead_id and latency_ms. Latency measures generation time only. Only send valid test messages if you intend to create real records. Repeating a message can create another conversation or follow-up task.

## Operating the workflow

Keep Ollama, FastAPI and n8n running. Check [FastAPI health](http://127.0.0.1:8000/health) and [n8n readiness](http://127.0.0.1:5678/healthz/readiness) after restarting. Use the existing published workflow. Gradio connects directly to FastAPI and does not exercise n8n.

BookLeaf-n8n.json is a backup for import into a fresh n8n instance. It contains credential references only. If importing elsewhere, create an HTTP Header Auth credential with name X-Webhook-Secret and the current WEBHOOK_SECRET value. Bind it to both the webhook and HTTP Request nodes before publishing. Update both the project and n8n credential when rotating the secret. The workflow disables normal execution payload saving.

## Test run a703879d00

| Check | Observed result |
|---|---|
| Missing authentication | HTTP 403 |
| Authenticated invalid email | HTTP 422 |
| Publishing cost | HTTP 200, FAQ, keyword response |
| Same author with a ready manuscript | HTTP 200, LeadQualify, semantic match and Mistral generation in 11.61 seconds, Call task |
| New support contact requesting a human | HTTP 200, Escalate, Follow-up task and verified local Slack payload |

Airtable readback confirmed two leads, three linked conversations with matching responses and two Todo tasks. The Leads tab contained one row per dummy email. Filter for `a703879d00` to identify the dummy records. Both tasks remain open. No test data was deleted.

The escalation request used a temporary local Slack receiver. Normal FastAPI configuration was restored after the test. Future escalations can notify the configured Slack channel. This webhook does not poll Gmail or send email. No real Slack or email delivery was tested. The Unknown intent and external service outages were not exercised in this run.
