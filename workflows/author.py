"""Local author portal. Only a reference crosses the n8n webhook."""
import asyncio, base64, json, re, secrets, sqlite3, time
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path
from zipfile import ZipFile, BadZipFile
from io import BytesIO
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from email_validator import validate_email, EmailNotValidError
from config import settings
from workflows.mail_automation import google, api

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / ".mail-state" / "submissions"
router = APIRouter()
LIMIT = 10 * 1024 * 1024
CATEGORIES = {"Publishing", "Pricing", "Rights and distribution", "Complaint", "Other"}
STAGES = {"Draft", "In revision", "Completed", "Planning"}

def db():
    STORE.mkdir(parents=True,exist_ok=True)
    con = sqlite3.connect(STORE/"portal.sqlite", isolation_level=None)
    con.execute("""CREATE TABLE IF NOT EXISTS submissions
        (nonce TEXT PRIMARY KEY, ref TEXT UNIQUE, created INTEGER, details TEXT, stage TEXT, receipt TEXT)""")
    return con

def check_file(filename, data):
    ext = Path(filename).suffix.lower()
    if len(data)>LIMIT or not data:
        raise HTTPException(422,"Choose a non-empty file up to 10 MB.")
    try:
        if ext==".pdf" and data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:]:
            return ext
        if ext==".txt" and data.decode("utf-8-sig").strip() and b"\0" not in data:
            return ext
        if ext==".docx":
            with ZipFile(BytesIO(data)) as z:
                if {"[Content_Types].xml","word/document.xml"} <= set(z.namelist()) and not any(n.endswith("vbaProject.bin") for n in z.namelist()):
                    return ext
    except (UnicodeError,BadZipFile):
        pass
    raise HTTPException(422,"Choose a PDF, DOCX or UTF-8 text manuscript.")

def validate(form):
    d={}
    for k,n in dict(name=80,email=254,phone=22,category=40,title=160,genre=80,language=45,
                    stage=30,words=7,budget=60,message=1800,nonce=36).items():
        v=str(form.get(k,"")).strip()
        if len(v)>n or (not v and k not in ("budget","words")) or (k!="message" and re.search(r"[\x00-\x1f<>]",v)):
            raise HTTPException(422,"Check the "+k+" field.")
        d[k]=v
    if not re.fullmatch(r"[a-f0-9-]{36}",d["nonce"]) or form.get("consent")!="yes":
        raise HTTPException(422,"Confirm consent and refresh if needed.")
    if not any(c.isalpha() for c in d["name"]) or len(d["name"])<2:
        raise HTTPException(422,"Enter your name.")
    try:
        d["email"]=validate_email(d["email"],check_deliverability=False,allow_smtputf8=False).normalized
    except EmailNotValidError:
        raise HTTPException(422,"Check your email address.") from None
    d["phone"]=re.sub(r"[\s()-]","",d["phone"])
    if not re.fullmatch(r"\+?[1-9][0-9]{9,14}",d["phone"]):
        raise HTTPException(422,"Enter 10–15 phone digits, optionally starting with +.")
    if d["category"] not in CATEGORIES or d["stage"] not in STAGES or (d["words"] and not re.fullmatch("[1-9][0-9]{0,6}",d["words"])):
        raise HTTPException(422,"Check category, stage and word count.")
    return d

def claim(payload):
    if not re.fullmatch(r"BL-[A-F0-9]{16}",payload.message):
        return None
    with closing(db()) as con:
        row=con.execute("SELECT details FROM submissions WHERE ref=? AND stage='queued'",(payload.message,)).fetchone()
        if row:
            d=json.loads(row[0])
            if d['email'].lower()==payload.email and con.execute("UPDATE submissions SET stage='processing' WHERE ref=? AND stage='queued'",(payload.message,)).rowcount:
                return d
    raise HTTPException(409,"Unknown or previously claimed reference.")

def describe(ref,d):
    return (f"{ref} | {d['category']} | {d['title']} | {d['genre']} | {d['language']} | {d['stage']}"
            f" | Words: {d['words'] or '-'} | Budget: {d['budget'] or '-'} | File: {d['file'] or 'None'}\n{d['message']}")

def confirm(email,ref):
    msg=EmailMessage()
    msg['To']=email
    msg['Subject']="BookLeaf | Submission received "+ref
    msg['Auto-Submitted']="auto-replied"
    msg.set_content("Thank you for contacting BookLeaf Publishing.\n\nWe received your submission. Your reference is "+ref+
                    ". Please keep it for follow-up. This receipt does not indicate approval for publication.")
    with google() as g:
        msg['From']=api(g,'profile')['emailAddress']
        return bool(api(g,"messages/send",body={"raw":base64.urlsafe_b64encode(msg.as_bytes()).decode()}).get("id"))

@router.get("/author")
def page():
    return FileResponse(ROOT/"ui"/"author.html",headers={"Cache-Control":"no-store","X-Frame-Options":"DENY"})

@router.post("/author/submit")
async def submit(request:Request):
    if request.headers.get("origin") not in ("http://localhost:8000","http://127.0.0.1:8000") or request.headers.get("X-BookLeaf")!="portal":
        raise HTTPException(403,"Open the local author portal.")
    if not request.headers.get("content-length","").isdigit() or int(request.headers["content-length"])>LIMIT+65536:
        raise HTTPException(413,"Maximum upload size is 10 MB.")
    ref="BL-"+secrets.token_hex(8).upper()
    async with request.form(max_files=1,max_fields=16) as form:
        d=validate(form)
        file=form.get("file")
        content=await file.read(LIMIT+1) if getattr(file,"filename",None) else None
        d["file"]=ref+check_file(file.filename,content) if content is not None else ""
    nonce=d.pop("nonce")
    with closing(db()) as con:
        if not con.execute("INSERT OR IGNORE INTO submissions VALUES(?,?,?,?,'queued',NULL)",
                           (nonce,ref,int(time.time()),json.dumps(d))).rowcount:
            old=con.execute("SELECT ref,receipt FROM submissions WHERE nonce=?",(nonce,)).fetchone()
            if old and old[1]:
                return json.loads(old[1])
            raise HTTPException(409,"Already submitted. Check reference "+(old[0] if old else ref))
        try:
            if content is not None:
                with (STORE/d["file"]).open("xb") as out:
                    out.write(content)
            async with httpx.AsyncClient(timeout=850,trust_env=False) as client:
                result=await client.post("http://127.0.0.1:5678/webhook/bookleaf-intake",
                    headers={"X-Webhook-Secret":settings.webhook_secret},
                    json=dict(name=d["name"],email=d["email"],phone=d["phone"],message=ref))
                result.raise_for_status()
                data=result.json()
                if data.get("submission_ref")!=ref or not data.get('lead_id'):
                    raise ValueError("Unconfirmed submission")
        except Exception:
            con.execute("UPDATE submissions SET stage='review' WHERE ref=?",(ref,))
            raise HTTPException(503,"Processing needs review. Keep reference "+ref+" and do not resubmit.") from None
        try:
            sent=await asyncio.to_thread(confirm,d["email"],ref)
        except Exception:
            sent=False
        receipt=dict(reference=ref,answer=data["response"],confirmation=sent)
        con.execute("UPDATE submissions SET stage=?,receipt=? WHERE ref=?",
                    ("sent" if sent else "check email",json.dumps(receipt),ref))
        return receipt
