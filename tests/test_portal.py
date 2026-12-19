from workflows import author as a
from fastapi.testclient import TestClient
from workflows.intake_pipeline import app
from unittest.mock import AsyncMock,MagicMock
import pytest
from types import SimpleNamespace

@pytest.fixture
def portal(monkeypatch,tmp_path):
    monkeypatch.setattr(a,"STORE",tmp_path)
    return TestClient(app,headers={"Origin":"http://localhost:8000","X-BookLeaf":"portal"})

data=dict(name="Demo Author",phone="9000000000",email="demo@example.com",nonce="a"*36,
          consent="yes",title="Waves",genre="Fiction",stage="Completed",language="English",
          category="Publishing",message="I have a manuscript ready")

@pytest.mark.parametrize("key,value",[("name",""),("email","bad"),("phone","abcdef"),("consent","no"),("words","-1")])
def test_validation(portal,key,value):
    assert portal.post("/author/submit",data={**data,key:value}).status_code==422

def test_upload(portal):
    assert portal.post("/author/submit",data=data,files={"file":("draft.pdf",b"invalid")}).status_code==422
    assert portal.post("/author/submit",data=data,headers={"Origin":"https://example.org"}).status_code==403

def test_once(portal,monkeypatch):
    async def post(url,headers,json):
        rec=a.claim(SimpleNamespace(**json))
        assert rec["message"]==data["message"]
        assert (a.STORE/rec["file"]).read_bytes()==b"My book"
        return MagicMock(json=lambda:dict(lead_id="test",submission_ref=json["message"],response="Thanks"))
    fake=AsyncMock(side_effect=post)
    monkeypatch.setattr(a.httpx.AsyncClient,'post',fake)
    mail=MagicMock(return_value=True)
    monkeypatch.setattr(a,'confirm',mail)
    one=portal.post("/author/submit",data=data,files={"file":("../../bad.txt",b"My book")})
    assert one.status_code==200 and one.json()['confirmation']
    assert portal.post("/author/submit",data=data).json()==one.json()
    fake.assert_awaited_once()
    mail.assert_called_once()
