# Airtable schema

BookLeaf uses three tables. A lead can have many conversations and many tasks. Use the linked Airtable record ID to follow a customer across tables. Email is the lookup key for incoming enquiries.

[Project setup](../README.md#windows-setup) · [Schema snapshot](../database/airtable_schema.json) · [Workflow guide](workflow_guide.md)

## Create the base

1. Create **Leads** first. Make **Name** its primary field. Add the non-link fields below.
2. Create **Conversations** with **UserMessage** as primary and **Tasks** with **Owner** as primary. Make each child link point to one Leads record.
3. Rename the reciprocal fields that Airtable adds in Leads to **Conversations** and **Tasks**. Avoid creating a second set of links.
4. Match capitalization, punctuation and select options exactly. Configure date fields to include time. Use the JSON snapshot for formatting details. Its record and field identifiers belong to the original base.
5. Set `AIRTABLE_BASE_ID` and `AIRTABLE_API_KEY` in the local environment. Grant record read and write access to this base. The default table names can be overridden using the [settings](../config/settings.py). Field names are fixed in the code.

## Leads

| Field | Airtable type | Meaning and allowed values |
| --- | --- | --- |
| Name | Single line text | Primary display name |
| Email | Email | Case-insensitive lookup key. Keep unique where possible |
| Phone | Phone number | Optional for the general webhook, required by the portal |
| Notes | Long text | Staff notes |
| Source | Single select | Webhook, Gmail, Manual, Form, WhatsApp |
| Status | Single select | New, Contacted, Qualified, Escalated, Closed |
| CreatedAt | Date with time | Creation timestamp supplied by the application |
| UpdatedAt | Date with time | Last lead update |
| Conversations | Linked records | Reverse link from Conversations.LeadID |
| Tasks | Linked records | Reverse link from Tasks.RelatedLead |

The [Airtable client](../integrations/airtable_client.py) updates the timestamp on an existing match. It preserves the original contact fields and source. A new submission from an existing author can therefore create a conversation without adding a lead. WhatsApp is a schema option only.

The reporting worker advances lead status by priority from New to Contacted, Qualified, Escalated and Closed. A later FAQ will not downgrade a qualified or escalated lead. Closing a task and closing a lead are separate actions.

## Conversations

| Field | Airtable type | Meaning and allowed values |
| --- | --- | --- |
| UserMessage | Long text | Primary field. Portal submissions include the BL reference and book details |
| LeadID | Linked record | Parent lead |
| LeadEmail | Email | Email used for history lookup |
| Intent | Single select | FAQ, LeadQualify, Escalate, Unknown |
| AIResponse | Long text | Reply text, including fixed responses |
| source | Single select | Optional legacy field. Web, WhatsApp, Email |
| ModelUsed | Single line text | Reply model or response source |
| LatencyMs | Number | Reply generation time in milliseconds |
| TotalProcessingMs | Number | Backend time through conversation logging, in milliseconds |
| FlaggedForReview | Checkbox | Conversation review flag |
| Time_stamp | Date with time | Conversation timestamp |

A saved FAQ or standard escalation acknowledgement can have zero generation time. Routing, Airtable and synchronous notifications still take time. The total excludes the final timing update, asynchronous Sheets refresh and subsequent email delivery. Historical records may lack totals or show the configured model even for a fixed response.

The lower-case **source** belongs to Conversations. The Sheets report prefers local event metadata for the channel. Gmail's BookLeaf-Review label is a separate mailbox state.

## Tasks

| Field | Airtable type | Meaning and allowed values |
| --- | --- | --- |
| Owner | Single line text | Primary field. Sales Team or Customer Support Team for new automated tasks |
| DueDate | Date with time | UTC timestamp representing the intended Indian deadline |
| Status | Single select | Todo, In Progress, Done |
| RelatedLead | Linked record | Parent lead |
| task_type | Single select | Call, Email, Follow-up |

Qualification creates a Sales Team Call due tomorrow at 23:59 IST. Escalation creates a Customer Support Team Follow-up due today at 23:59 IST. Both start as Todo. For example, 18:29 UTC is 23:59 IST on the same date. The client removes Title and Priority before insertion. They are internal task attributes.

## Verify a submission

- Search Conversations for the receipt reference. Follow LeadID to the lead and inspect its Tasks links. The manuscript stays on the local host.
- Compare the task record ID and owner with the Tasks worksheet, columns I and D. Conversations columns F, G and L show the reply source and timings.
- If data differs, check [reporting.py](../integrations/reporting.py) and the API log before resubmitting. A repeat can create another task. Treat Airtable as the source of truth for managed worksheet data.
