"""Drive real BookLeaf routing and reporting with in-memory service boundaries."""
from unittest.mock import MagicMock, AsyncMock
from fastapi.testclient import TestClient
from workflows import intake_pipeline as api
from integrations import reporting as rep
from integrations.sheet_layout import TABS


def test_full_report(monkeypatch, tmp_path):
    conns, tasks = [], []
    lead = {"id":"lead01","fields":{"Name":"Kavya Rao","Email":"kavya@example.com",
            "Status":"New","Source":"Form"},"createdTime":"2026-12-17T20:00:00Z"}
    def record(items, obj):
        row = dict(id="row"+str(len(items)+1), fields=obj.to_airtable_fields(),
                   createdTime="2026-12-17T20:00:00Z")
        items.append(row)
        return row
    def update(changes):
        assert len(changes)==1 and changes[0]["id"]==lead["id"]
        lead["fields"].update(changes[0]["fields"])
        return [lead]
    fake=MagicMock()
    fake.upsert_lead.return_value=lead
    fake.get_conversation_history.return_value=[]
    fake.log_conversation.side_effect=lambda x:record(conns,x)
    fake.create_task.side_effect=lambda x:record(tasks,x)
    fake.leads_table.all.return_value=[lead]
    fake.leads_table.batch_update.side_effect=update
    fake.conversations_table.all.return_value=conns
    fake.tasks_table.all.return_value=tasks
    monkeypatch.setattr(api,"airtable",fake)
    monkeypatch.setattr(rep,"airtable",fake)
    monkeypatch.setattr(rep,"ROOT",tmp_path)
    monkeypatch.setattr(api.settings,"webhook_secret","sample")
    monkeypatch.setattr(api.settings,"sheets_spreadsheet_id","test")
    monkeypatch.setattr(api.slack,"notify_sales",AsyncMock(return_value=True))
    monkeypatch.setattr(api.slack,"notify_escalation",AsyncMock(return_value=True))
    monkeypatch.setattr(api.ollama,"generate",AsyncMock(return_value=("Which genre?",20)))
    from workflows.routing import semantic_router
    monkeypatch.setattr(semantic_router,"route",lambda text:("LeadQualify",0.99))
    with rep.closing(rep.ledger()) as db, db:
        db.execute("INSERT INTO seen VALUES('seed')")
    client=TestClient(api.app,headers={"X-Webhook-Secret":"sample"})
    service=MagicMock()
    monkeypatch.setattr(rep.sheets,"_get_service",lambda:service)
    book=service.spreadsheets.return_value
    props=[dict(properties=dict(sheetId=s,title=k,gridProperties={"rowCount":1000})) for k,s in TABS.items()]
    book.get.return_value.execute.return_value={"sheets":props}
    book.values.return_value.batchGet.return_value.execute.return_value={
        "valueRanges":[{"values":[head]} for head in rep.HEADERS.values()]}
    for n,(text,status) in enumerate([("How much does publishing cost?","Contacted"),
            ("I have a manuscript ready","Qualified"),("Complaint: speak to a manager","Escalated"),
            ("How long does publishing take?","Escalated")],1):
        resp=client.post("/webhook/n8n",json=dict(name="Kavya Rao",email="kavya@example.com",message=text))
        assert resp.status_code==200
        totals=rep.sync()
        assert lead["fields"]["Status"]==status
        assert totals["Leads"]==1 and totals["Conversations"]==n
    assert [t["fields"]["Owner"] for t in tasks]==["Sales Team","Customer Support Team"]
    api.slack.notify_sales.assert_awaited_once()
    assert totals=={"Leads":1,"Conversations":4,"Tasks":2,"Escalations":1}
    assert rep.sync()==totals and fake.leads_table.batch_update.call_count==3
    requests=book.batchUpdate.call_args.kwargs["body"]["requests"]
    assert {r["updateCells"]["start"]["sheetId"] for r in requests if "updateCells" in r}==set(TABS.values())
    escalation=next(r["updateCells"] for r in requests if "updateCells" in r and r["updateCells"]["start"]["sheetId"]==TABS["Escalations"])
    assert escalation["rows"][1]["values"][2]["userEnteredValue"]["stringValue"]=="Accepted"
    assert escalation["rows"][1]["values"][8]["userEnteredValue"]["stringValue"]==tasks[-1]["id"]
