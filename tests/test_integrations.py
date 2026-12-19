"""
tests/test_integrations.py
Unit tests for Airtable and Slack clients (all network calls mocked).
"""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from database.schema import Lead, Conversation, Task


class TestLeadSchema:
    def test_lead_to_airtable_fields(self):
        lead = Lead(name="Test User", email="test@example.com")
        fields = lead.to_airtable_fields()
        assert fields["Name"]  == "Test User"
        assert fields["Email"] == "test@example.com"
        assert fields["Status"] == "New"
        assert fields["Source"] == "Webhook"

    def test_conversation_to_airtable_fields(self):
        conv = Conversation(
            lead_id="rec123",
            lead_email="test@example.com",
            user_message="Hello",
            ai_response="Hi there!",
            intent="FAQ",
            latency_ms=250,
        )
        fields = conv.to_airtable_fields()
        assert fields["Intent"]    == "FAQ"
        assert fields["LatencyMs"] == 250
        assert fields["FlaggedForReview"] is False

    def test_task_to_airtable_fields(self):
        task = Task(title="Follow up with Priya", priority="High")
        fields = task.to_airtable_fields()
        assert fields["Priority"] == "High"
        assert fields["Status"]   == "Todo"


class TestSlackClient:
    @pytest.mark.asyncio
    async def test_notify_skips_when_no_url(self):
        from integrations.slack_client import SlackClient
        client = SlackClient()
        client.webhook_url = ""  # force empty
        result = await client.notify("Test", "Body")
        assert result is False

    @pytest.mark.asyncio
    async def test_notify_escalation_uses_high_urgency(self):
        import httpx
        from integrations.slack_client import SlackClient

        client = SlackClient()
        client.webhook_url = "https://hooks.slack.com/fake"

        mock_resp = MagicMock()
        mock_resp.text = "ok"

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp):
            result = await client.notify_escalation("Priya", "priya@example.com", "Urgent!")
            assert result is True


def test_crm_preservation_and_failed_lookup():
    import pytest
    from unittest.mock import MagicMock, patch
    from integrations.airtable_client import airtable
    from database.schema import Lead
    table = MagicMock()
    lead = Lead(name="Test", email="test@example.com")
    with patch.object(airtable, "leads_table", table):
        table.first.return_value = {"id": "existing"}
        airtable.upsert_lead(lead)
        assert set(table.update.call_args.args[1]) == {"UpdatedAt"}
        table.first.side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            airtable.upsert_lead(lead)
        table.create.assert_not_called()


def test_history_order_and_task_fields():
    from unittest.mock import patch
    from integrations.airtable_client import airtable
    from database.schema import Task
    with patch.object(airtable, "conversations_table") as conv:
        conv.all.return_value = [6, 5, 4, 3]
        assert airtable.get_conversation_history("a@example.com")[-2:] == [5, 6]
        assert conv.all.call_args.kwargs["sort"] == ["-Time_stamp"]
    with patch.object(airtable, "tasks_table") as tasks:
        tasks.create.return_value = {"id": "id"}
        airtable.create_task(Task(title="Test"))
        assert set(tasks.create.call_args.args[0]) == {
            "Owner", "Status", "task_type", "RelatedLead", "DueDate"
        }


def test_sheet_migration_guard():
    from integrations.sheet_layout import publish
    from integrations.reporting import HEADERS
    book=MagicMock()
    book.get.return_value.execute.return_value={"sheets":[{"properties":{"title":"Leads","sheetId":0,"gridProperties":{"rowCount":1000}}}]}
    book.values.return_value.batchGet.return_value.execute.return_value={"valueRanges":[{"values":[["Unmanaged"]]}]}
    with pytest.raises(ValueError):
        publish(book,"test",{k:[v] for k,v in HEADERS.items()},1,install=True)
    book.batchUpdate.assert_not_called()


@pytest.mark.parametrize("start,events,end", [
    ("New",["FAQ"],"Contacted"),("Contacted",["LeadQualify"],"Qualified"),
    ("Qualified",["FAQ"],"Qualified"),("Qualified",["Escalate"],"Escalated"),
    ("Escalated",["FAQ","LeadQualify"],"Escalated"),("Closed",["Escalate"],"Closed")])
def test_status_transitions(start,events,end):
    from integrations.reporting import advance
    assert advance(start,events)==end


def test_manual_change_and_duplicate_event():
    from integrations.reporting import status_changes
    lead={"id":"lead","fields":{"Status":"Contacted"}}
    event={"id":"event","fields":{"Intent":"Escalate","LeadID":["lead"]}}
    assert not list(status_changes([lead],[event],{"event"}))
    assert not list(status_changes([lead],[event],set()))
    assert list(status_changes([lead],[event],{"old"}))[0]["fields"]["Status"]=="Escalated"


def test_untrusted_text_and_ist():
    from integrations.sheet_layout import value
    from integrations.reporting import stamp
    assert value("=1+1")=={"userEnteredValue":{"stringValue":"=1+1"}}
    assert stamp("2026-12-17T18:30:00Z")==stamp("2026-12-18T00:00:00+05:30")
