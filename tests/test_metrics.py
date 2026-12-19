from unittest.mock import MagicMock,AsyncMock
from fastapi.testclient import TestClient
import pytest,time
from workflows import intake_pipeline as api
from integrations import reporting as rep

@pytest.mark.parametrize("intent,message,model",[
    ("FAQ","How much does publishing cost?","No LLM - saved FAQ"),
    ("Escalate","[DEMO] I need a refund for my publishing package.","No LLM - escalation"),
    ("LeadQualify","I have a manuscript ready","returned-model"),
    ("Unknown","Hello there","returned-model"),
])
def test_reply_metrics(monkeypatch,intent,message,model):
    fields={}
    fake=MagicMock()
    fake.create_task.return_value={"id":"demo-task"}
    fake.upsert_lead.return_value={"id":"demo"}
    def save(conv):
        fields.update(conv.to_airtable_fields())
        time.sleep(.005)
        return {"id":"conv"}
    def update(cid,data):
        assert cid=="conv"
        fields.update(data)
        return {"fields":fields}
    fake.log_conversation.side_effect=save
    fake.conversations_table.update.side_effect=update
    monkeypatch.setattr(api,"airtable",fake)
    monkeypatch.setattr(api.settings,"webhook_secret","demo")
    monkeypatch.setattr(rep,"remember",MagicMock())
    monkeypatch.setattr(rep,"request_sync",MagicMock())
    monkeypatch.setattr(api.slack,"notify_sales",AsyncMock(return_value=True))
    monkeypatch.setattr(api.slack,"notify_escalation",AsyncMock(return_value=True))
    monkeypatch.setattr(api,"classify_intent",AsyncMock(return_value=(intent,"test")))
    async def generate(body):
        time.sleep(.004)
        return {"model":"returned-model","response":"Which genre?"}
    monkeypatch.setattr(api.ollama,"_call_ollama",generate)
    result=TestClient(api.app).post("/webhook/incoming",headers={"X-Webhook-Secret":"demo"},
        json=dict(name="Kavya Rao",email="demo@example.com",message=message,session_turns=[])).json()
    assert result["metrics_saved"] and fields["ModelUsed"]==result["model_used"]==model
    assert fields["TotalProcessingMs"]==result["total_processing_ms"]>=result["latency_ms"]+4
    assert (result["latency_ms"]>0)==(model=="returned-model")
    row=rep.tables([], [{"id":"conv","fields":fields,"createdTime":"2026-12-18T10:00:00Z"}],[],{})["Conversations"][1]
    assert (row[5],row[6],row[11])==(model,result["latency_ms"],result["total_processing_ms"])

