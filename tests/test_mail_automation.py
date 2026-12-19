import pytest
from email.message import EmailMessage
from fastapi import HTTPException
from workflows import mail_automation as m

def sample():
    x=EmailMessage()
    x["From"]="Ananya Iyer <ananya@example.com>"
    x["Message-ID"]="<bookleaf.test@example.com>"
    x["Subject"]="My manuscript"
    x["Authentication-Results"]="mx.google.com; dmarc=pass header.from=example.com"
    x.set_content("I have a manuscript ready")
    return x

def test_plain_mail():
    assert m.parse_mail(sample().as_bytes(),["me@example.com"])["name"]=="Ananya Iyer"

@pytest.mark.parametrize("h,v", [("Reply-To","other@example.com"),("List-Id","list"),("Auto-Submitted","auto-replied"),("Precedence","bulk"),("X-Auto-Response-Suppress","All")])
def test_suppress(h,v):
    x=sample()
    x[h]=v
    with pytest.raises(ValueError):
        m.parse_mail(x.as_bytes(),["me@example.com"])

def test_unverified():
    x=sample()
    del x["Authentication-Results"]
    with pytest.raises(ValueError):
        m.parse_mail(x.as_bytes(),["me@example.com"])

def test_self():
    with pytest.raises(ValueError):
        m.parse_mail(sample().as_bytes(),["ananya@example.com"])

def test_single_send(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"ROOT",tmp_path)
    with m.closing(m.db()) as c:
        c.execute("INSERT INTO jobs(id,stage) VALUES('abc','ready')")
    m.transition("abc","ready","sending")
    with pytest.raises(HTTPException):
        m.transition("abc","ready","sending")


@pytest.mark.parametrize("draft", ["Subject: Test\nDear Author, we received your manuscript", "How many words is your", "What is your bank account and word count?", "What genre? When?"])
def test_unusable_draft(draft):
    assert m.safe_question(draft,"LeadQualify").endswith("roughly how many words is it?")


def test_good_draft():
    question="What genre best describes your manuscript?"
    assert m.safe_question(question,"LeadQualify").endswith(question)
