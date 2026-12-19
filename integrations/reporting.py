"""Airtable-backed reporting. Store only delivery metadata and identities locally."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import asyncio
import sqlite3
from threading import Lock

from loguru import logger
from config import settings
from integrations.airtable_client import airtable
from integrations.sheets_client import sheets
from integrations.sheet_layout import publish

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parents[1] / ".mail-state"
LOCK = Lock()
HEADERS = {
    "Leads": ["Name","Email","Phone","Status","Source","Notes","Created IST","Updated IST","Conversations","Open tasks","Lead ID","Verified contact"],
    "Conversations": ["Time IST","Lead email","Intent","Message","Response","Reply model / source","AI generation ms","Review","Source","Lead ID","Conversation ID","Total processing ms"],
    "Tasks": ["Due IST","Status","Type","Owner","Lead name","Lead email","Created IST","Lead ID","Task ID"],
    "Escalations": ["Time IST","Lead email","Slack","Complaint or request","Acknowledgement","Open follow-ups","Lead ID","Conversation ID","Task ID"]
}
PRIORITY = ["New","Contacted","Qualified","Escalated","Closed"]
STATE = {"LeadQualify":"Qualified","Escalate":"Escalated","FAQ":"Contacted","Unknown":"Contacted"}


def advance(current, intents):
    current = current or "New"
    if current not in PRIORITY:
        return current
    return max([current] + [STATE.get(i,"New") for i in intents], key=PRIORITY.index)


def ledger():
    ROOT.mkdir(exist_ok=True)
    db = sqlite3.connect(ROOT/"reporting.sqlite", timeout=20)
    db.row_factory = sqlite3.Row
    db.executescript("""
      CREATE TABLE IF NOT EXISTS events (cid TEXT PRIMARY KEY, source TEXT, slack TEXT, task TEXT, mail TEXT);
      CREATE TABLE IF NOT EXISTS seen (cid TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS original_status (lid TEXT PRIMARY KEY, status TEXT, proposed TEXT);
    """)
    return db


def remember(cid, source, slack="", task="", mail=""):
    if not cid:
        return
    with closing(ledger()) as db, db:
        db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?)", (cid,source,slack,task,mail))


def metadata(db):
    result = {r["cid"]:dict(r) for r in db.execute("SELECT * FROM events")}
    if (ROOT/"jobs.sqlite").exists():
        with closing(sqlite3.connect((ROOT/"jobs.sqlite").as_uri()+"?mode=ro",uri=True)) as mail:
            history = dict(mail.execute("SELECT id,slack FROM jobs WHERE intent='Escalate'"))
        for v in result.values():
            if v["mail"]:
                v["slack"] = history.get(v["mail"]) or "pending"
    return result


def stamp(value):
    if not value:
        return ""
    local = datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(IST)
    return (local.replace(tzinfo=None) - datetime(1899,12,30)).total_seconds()/86400


def status_changes(leads, conversations, seen):
    additions = defaultdict(list)
    for row in conversations:
        if row["id"] not in seen:
            f = row["fields"]
            for lid in f.get("LeadID",[]):
                additions[lid].append(f.get("Intent"))
    for row in leads:
        old = row["fields"].get("Status")
        # First import preserves manually assigned pipeline stages.
        if not seen and old not in (None,"","New"):
            continue
        target = advance(old,additions[row["id"]])
        if old != target:
            yield {"id":row["id"], "fields":{"Status":target}}


def tables(leads, convs, tasks, meta):
    out = {k:[v] for k,v in HEADERS.items()}
    by_id = {r["id"]:r["fields"] for r in leads}
    verified = {r["fields"].get("LeadEmail","").lower() for r in convs
                if meta.get(r["id"],{}).get("mail")}
    counts, opened, pending = Counter(), Counter(), Counter()
    for r in sorted(tasks,key=lambda x:(x["fields"].get("DueDate") or "z",x["id"])):
        f=r["fields"]
        ids=f.get("RelatedLead",[])
        for i in ids:
            if f.get("Status")!="Done":
                opened[i]+=1
                if f.get("task_type")=="Follow-up":
                    pending[i]+=1
        def joined(field):
            return ", ".join(str(by_id.get(i,{}).get(field,"")) for i in ids)
        out["Tasks"].append([stamp(f.get("DueDate")),f.get("Status",""),f.get("task_type",""),
            f.get("Owner",""),joined("Name"),joined("Email"),stamp(r.get("createdTime")),", ".join(ids),r["id"]])
    for r in sorted(convs,key=lambda x:(x["fields"].get("Time_stamp") or x["createdTime"],x["id"]),reverse=True):
        f=r["fields"]
        ids=f.get("LeadID",[])
        counts.update(ids)
        link=", ".join(ids)
        m=meta.get(r["id"],{})
        at=stamp(f.get("Time_stamp") or r["createdTime"])
        email=f.get("LeadEmail","")
        text=f.get("UserMessage","")
        answer=f.get("AIResponse","")
        out["Conversations"].append([at,email,f.get("Intent",""),text,answer,f.get("ModelUsed",""),
            f.get("LatencyMs",""),"Yes" if f.get("FlaggedForReview") else "No",
            m.get("source") or f.get("source",""),link,r["id"],f.get("TotalProcessingMs","")])
        if f.get("Intent")=="Escalate":
            slack={"sent":"Accepted","failed":"Failed","pending":"Pending","uncertain":"Unconfirmed",
                   "disabled":"Disabled","local":"Local test"}.get(m.get("slack"),"Unknown")
            out["Escalations"].append([at,email,slack,text,answer,sum(pending[i] for i in ids),link,r["id"],m.get("task","")])
    for r in sorted(leads,key=lambda x:(x["fields"].get("CreatedAt") or x["createdTime"],x["id"])):
        f=r["fields"]
        i=r["id"]
        out["Leads"].append([f.get(k,"") for k in ["Name","Email","Phone","Status","Source","Notes"]]+
            [stamp(f.get("CreatedAt") or r["createdTime"]),stamp(f.get("UpdatedAt")),counts[i],opened[i],i,
             f.get("Email","") if f.get("Email","").lower() in verified and
             not f.get("Email","").lower().endswith(("@example.com","@example.org","@example.net","@example.invalid")) else ""])
    return out


def sync(*, install=False, dry=False, original=None, backup=None):
    with LOCK, closing(ledger()) as db:
        leads,convs,tasks = [t.all() for t in (airtable.leads_table,airtable.conversations_table,airtable.tasks_table)]
        seen={r[0] for r in db.execute("SELECT cid FROM seen")}
        changes=list(status_changes(leads,convs,seen))
        old={r["id"]:r["fields"].get("Status") for r in leads}
        if dry:
            return Counter(x["fields"]["Status"] for x in changes)
        if install:
            if not backup or backup==original or settings.sheets_spreadsheet_id!=original:
                raise ValueError("Expected separate backup and verified live spreadsheet")
            book=sheets._get_service().spreadsheets()
            def snapshot(sid):
                return book.values().get(spreadsheetId=sid,range="Leads!A:L",valueRenderOption="FORMULA").execute()["values"]
            before=snapshot(backup)
            if len(before)!=45 or before!=snapshot(original):
                raise ValueError("Workbook changed since backup")
            if (len(leads),len(convs),len(tasks))!=(46,108,34) or seen:
                raise ValueError("Record counts changed")
            if Counter(r["fields"]["Status"] for r in changes)!={"Escalated":18,"Qualified":10,"Contacted":10,"New":3}:
                raise ValueError("Unexpected migration totals")
        elif not db.execute("SELECT 1 FROM original_status LIMIT 1").fetchone() and not seen:
            raise RuntimeError("Reporting ledger not initialized")
        if changes:
            with db:
                db.executemany("INSERT OR IGNORE INTO original_status VALUES(?,?,?)",
                    [(r["id"],old[r["id"]],r["fields"]["Status"]) for r in changes])
        def write():
            data=tables(leads,convs,tasks,metadata(db))
            with sheets._lock:
                publish(sheets._get_service().spreadsheets(),settings.sheets_spreadsheet_id,data,
                        stamp(datetime.now(timezone.utc).isoformat()),install=install)
            return {k:len(v)-1 for k,v in data.items()}
        if install:
            # Validate and commit the entire Sheets batch before changing CRM statuses.
            planned={r["id"]:r["fields"]["Status"] for r in changes}
            for row in leads:
                if row["id"] in planned:
                    row["fields"]["Status"]=planned[row["id"]]
            counts=write()
        if changes:
            updates=airtable.leads_table.batch_update(changes)
            statuses={r["id"]:r["fields"]["Status"] for r in updates}
            if statuses!={r["id"]:r["fields"]["Status"] for r in changes}:
                raise RuntimeError("Status readback mismatch")
            for r in leads:
                if r["id"] in statuses:
                    r["fields"]["Status"]=statuses[r["id"]]
        with db:
            db.executemany("INSERT OR IGNORE INTO seen VALUES(?)",[(r["id"],) for r in convs])
        return counts if install else write()


event=asyncio.Event()


def request_sync():
    event.set()


async def worker():
    if not settings.sheets_spreadsheet_id:
        return
    delay=10
    while True:
        try:
            await asyncio.wait_for(event.wait(),timeout=delay)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(2)
        event.clear()
        try:
            result=await asyncio.to_thread(sync)
            logger.info("Google Sheets reporting refreshed: {}",result)
            delay=7200
        except Exception as exc:
            logger.error("Reporting refresh failed: {}. Retrying in five minutes.",type(exc).__name__)
            delay=300
