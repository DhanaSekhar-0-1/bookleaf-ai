"""
integrations/airtable_client.py

FIXES:
  - sort=[{"field":...}] → sort=["-Time_stamp"]  (pyairtable v3 API change)
  - .all(max_records=1)  → .first()              (pyairtable v3 efficiency)
  - Formula uses double-quote syntax — safe for emails with apostrophes
  - health_check uses .first() not .all(max_records=1)
  - create_task() unchanged — correctly implemented, just never called (fixed in pipeline)
"""

from pyairtable import Api
from loguru import logger
from config import settings


class AirtableClient:
    def __init__(self):
        self._api  = Api(settings.airtable_api_key)
        self._base = self._api.base(settings.airtable_base_id)

        self.leads_table         = self._base.table(settings.airtable_leads_table)
        self.conversations_table = self._base.table(settings.airtable_conversations_table)
        self.tasks_table         = self._base.table(settings.airtable_tasks_table)

        logger.info(f"Airtable initialised | Base={settings.airtable_base_id}")

    # ── Leads ──────────────────────────────────────────────────────────────────

    def find_lead_by_email(self, email: str):
        if not email:
            return None
        try:
            safe   = email.lower().replace('"', '')
            record = self.leads_table.first(formula=f'LOWER({{Email}})=LOWER("{safe}")')
            return record
        except Exception as e:
            logger.error("Lead lookup failed")
            raise

    def upsert_lead(self, lead):
        if not lead.email:
            raise ValueError("Lead email is required")
        try:
            existing = self.find_lead_by_email(lead.email)
            if existing:
                rid     = existing["id"]
                updated = self.leads_table.update(rid, {
                    "UpdatedAt": lead.updated_at,
                })
                logger.info(f"Lead updated | id={rid} | email={lead.email}")
                return updated
            created = self.leads_table.create(lead.to_airtable_fields())
            if "id" not in created:
                raise RuntimeError("Airtable create: missing record id")
            logger.info(f"Lead created | id={created['id']} | email={lead.email}")
            return created
        except Exception as e:
            logger.error(f"upsert_lead error: {e}")
            raise

    def update_lead_status(self, record_id: str, status: str):
        try:
            return self.leads_table.update(record_id, {"Status": status})
        except Exception as e:
            logger.error(f"update_lead_status error: {e}")
            raise

    # ── Conversations ──────────────────────────────────────────────────────────

    def log_conversation(self, conv):
        try:
            record = self.conversations_table.create(conv.to_airtable_fields())
            if "id" not in record:
                raise RuntimeError("Conversation insert failed")
            return record
        except Exception as e:
            logger.error(f"log_conversation error: {e}")
            raise

    def get_conversation_history(self, lead_email: str, limit: int = 4) -> list[dict]:
        """
        Limit to newest records, then return in chronological order.
        """
        if not lead_email:
            return []
        try:
            safe    = lead_email.lower().replace('"', '')
            records = self.conversations_table.all(
                formula=f'LOWER({{LeadEmail}})=LOWER("{safe}")',
                sort=["-Time_stamp"],    # FIX: string not dict
                max_records=limit,
            )
            return list(reversed(records or []))
        except Exception as e:
            logger.error(f"get_conversation_history error: {e}")
            return []

    # ── Tasks ──────────────────────────────────────────────────────────────────

    def create_task(self, task) -> dict:
        """
        Create one task with the supported Airtable fields.
        """
        try:
            fields = task.to_airtable_fields()
            # Match the exported Tasks table. Never retry an ambiguous write.
            fields.pop("Title", None)
            fields.pop("Priority", None)
            record = self.tasks_table.create(fields)
            if "id" not in record:
                raise RuntimeError("Task creation failed")
            logger.info(f"Task created | id={record['id']} | title={task.title}")
            return record
        except Exception as e:
            logger.error(f"create_task error: {e}")
            raise

    # ── Health check ───────────────────────────────────────────────────────────

    def health_check(self) -> bool:
        try:
            self.leads_table.first()
            logger.info("Airtable connection OK")
            return True
        except Exception as e:
            logger.error(f"Airtable health check FAILED: {e}")
            return False


airtable = AirtableClient()