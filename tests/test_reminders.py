from datetime import datetime, timedelta
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient
from workflows import reminders as r
from workflows.intake_pipeline import app

START = datetime.fromisoformat("2026-12-19T09:00:00+05:30")

def record(i, due, status="Todo", kind="Follow-up"):
    return {"id": f"rec{i}", "fields": {"DueDate":due,"Status":status,"task_type":kind}}


def test_windows():
    rows=[record(1,"2026-12-19T03:29:59Z"),record(2,"2026-12-19T03:30:00Z","In Progress","Call"),
          record(3,"2026-12-20T03:29:59Z"), record(4,"2026-12-20T03:30:00Z"),
          record(5,"2026-12-18T00:00:00Z","Done"),record(6,"2026-12-18T00:00:00Z",kind="Email"),
          record(7,None),record(8,"invalid")]
    late,soon,ignored=r.classify(rows+rows[:2],START)
    assert [x.task_id for x in late]==["rec1"]
    assert [x.task_id for x in soon]==["rec2","rec3"]
    assert ignored==2
    assert r.classify(rows,START+timedelta(days=1))[1][0].task_id=="rec4"


@pytest.fixture
def services(monkeypatch,tmp_path):
    monkeypatch.setattr(r,"ROOT",tmp_path)
    crm=MagicMock()
    crm.tasks_table.all.return_value=[record(1,"2026-12-18T18:29:00Z"),record(2,"2026-12-19T18:29:00Z",kind="Call")]
    monkeypatch.setattr(r,"airtable",crm)
    monkeypatch.setattr(r.settings,"slack_webhook_url","https://example.invalid/test")
    send=MagicMock()
    send.return_value.status_code=200
    send.return_value.text="ok"
    monkeypatch.setattr(r.httpx,"post",send)
    return crm,send


def test_once_per_indian_day(services):
    crm,send=services
    assert r.dispatch("daily",START)["status"]=="accepted"
    assert r.dispatch("daily",START+timedelta(minutes=1))["status"]=="duplicate_suppressed"
    assert send.call_count==1
    assert r.dispatch("daily",START+timedelta(days=1))["overdue"]==2
    assert send.call_count==2


def test_preview_and_no_empty_notification(services):
    crm,send=services
    assert r.dispatch("preview",START)["status"]=="preview_only"
    assert r.dispatch("daily",START-timedelta(seconds=1))["status"]=="outside_schedule"
    crm.tasks_table.all.return_value=[]
    assert r.dispatch("daily",START)["status"]=="empty"
    send.assert_not_called()


def test_timeout_not_resent(services):
    _,send=services
    send.side_effect=r.httpx.ReadTimeout("timeout")
    with pytest.raises(r.HTTPException):
        r.dispatch("daily",START)
    assert r.dispatch("daily",START)["previous"]=="unconfirmed"
    send.assert_called_once()


def test_access_and_mode(services,monkeypatch):
    monkeypatch.setattr(r.settings,"webhook_secret","test-secret")
    client=TestClient(app)
    path="/automation/reminders"
    assert client.post(path,json={"mode":"daily"}).status_code==401
    assert client.post(path,headers={"X-Webhook-Secret":"test-secret"},json={"mode":"other"}).status_code==422


def test_digest_size(services):
    rows=[record(i,"2026-12-18T18:29:00Z") for i in range(70)]
    late,soon,_=r.classify(rows,START)
    text=r.payload(START,late,soon)["blocks"][2]["text"]["text"]
    assert len(text)<3000 and "35 more" in text and "23:59" in text
