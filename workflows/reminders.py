"""Daily IST reminder digest. Airtable is read-only here."""
from collections import namedtuple
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
import json
import sqlite3
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel

from config import settings
from integrations.airtable_client import airtable
from integrations.reporting import IST
from database.schema import TASK_OWNERS
from integrations.sheet_layout import TABS

ROOT = Path(__file__).resolve().parents[1] / ".mail-state"
Item = namedtuple("Item", "due kind task_id owner")


def classify(records, start):
    """Half-open window so exactly 09:00 tomorrow appears in tomorrow's digest."""
    overdue, upcoming = [], []
    ignored = 0
    start = start.astimezone(IST)
    seen = set()
    for row in records:
        f = row["fields"]
        if f.get("Status") not in {"Todo", "In Progress"} or f.get("task_type") not in {"Call", "Follow-up"}:
            continue
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        try:
            due = datetime.fromisoformat(f["DueDate"].replace("Z", "+00:00"))
            if due.tzinfo is None:
                raise ValueError("No timezone")
            due = due.astimezone(IST)
        except (AttributeError, ValueError, KeyError, TypeError):
            ignored += 1
            continue
        owner = f.get("Owner") or "Unassigned"
        if owner not in TASK_OWNERS.values() and owner != "Unassigned":
            owner = "See Tasks"
        item = Item(due, f["task_type"], row["id"], owner)
        if due < start:
            overdue.append(item)
        elif due < start + timedelta(days=1):
            upcoming.append(item)
    return sorted(overdue), sorted(upcoming), ignored


def payload(start, late, soon, demo=False):
    title = ("[TEST ONLY] " if demo else "") + "BookLeaf | Task reminders"
    note = "Simulated time. Dummy tasks only. No action required.\n" if demo else ""
    blocks = [{"type": "header", "text": {"type": "plain_text", "text": title}},
              {"type": "section", "text": {"type": "plain_text", "text":
               note + start.strftime("%d %b %Y, %H:%M IST") + "  |  All deadlines in IST"}}]
    for label, items in [("Overdue", late), ("Due in the next 24 hours", soon)]:
        lines = [f"*{label} ({len(items)})*"]
        # Fixed internal types, dates and Airtable IDs only. No customer text or addresses.
        for item in items[:35]:
            lines.append(f"• {item.kind} · {item.owner} · {item.due:%d %b %Y, %H:%M}  ·  `{item.task_id}`")
        if len(items) > 35:
            lines.append(f"Plus {len(items)-35} more in Tasks.")
        blocks.append({"type":"section","text":{"type":"mrkdwn","text":"\n".join(lines)}})
    url = f"https://docs.google.com/spreadsheets/d/{settings.sheets_spreadsheet_id}/edit#gid={TABS['Tasks']}"
    blocks.append({"type":"section","text":{"type":"mrkdwn","text":f"<{url}|Open Tasks> · Match the task ID to the lead and owner."}})
    return {"text":f"{title} — {len(late)} overdue, {len(soon)} upcoming",
            "blocks":blocks, "unfurl_links":False, "unfurl_media":False}


def ledger():
    ROOT.mkdir(exist_ok=True)
    c = sqlite3.connect(ROOT / "reminders.sqlite", timeout=15, isolation_level=None)
    c.execute("""CREATE TABLE IF NOT EXISTS digests (
        slot TEXT PRIMARY KEY, status TEXT, overdue INTEGER, upcoming INTEGER,
        skipped INTEGER, posted_at INTEGER, http_status INTEGER)""")
    return c


def dispatch(mode, now):
    now = now.astimezone(IST)
    start = now.replace(hour=9, minute=0, second=0, microsecond=0)
    demo = False
    # A preview can only send a simulation if a one-time local fixture is explicitly armed.
    fixture = ROOT / "reminder-fixture.json"
    if mode == "preview" and fixture.is_file():
        test = json.loads(fixture.read_text(encoding="utf-8-sig"))
        if test["expires"] < time.time():
            raise HTTPException(409, "Expired test fixture")
        demo = True
        start = datetime.fromisoformat(test["start"]).astimezone(IST)
        records = [airtable.tasks_table.get(i) for i in test["tasks"]]
        lead = airtable.leads_table.get(test["lead"])["fields"]
        if (not lead.get("Email","").endswith("@example.com") or "DEMO" not in lead.get("Name","")
                or not all(t["fields"].get("RelatedLead")==[test["lead"]] for t in records)):
            raise HTTPException(409, "Only isolated dummy records can be used")
    else:
        if mode == "daily" and now.hour != 9:
            return {"status":"outside_schedule"}
        records = airtable.tasks_table.all(fields=["DueDate", "Status", "task_type", "Owner"])
    late, soon, skipped = classify(records, start)
    counts = {"overdue":len(late), "upcoming":len(soon), "invalid_dates":skipped}
    if mode == "preview" and not demo:
        return dict(status="preview_only", **counts)
    if demo and (len(late),len(soon)) != (1,1):
        raise HTTPException(409,"Fixture no longer represents both time windows")
    if not late and not soon:
        return dict(status="empty", **counts)
    if not settings.slack_webhook_url:
        raise HTTPException(503,"Slack webhook missing")
    slot = ("demo:" if demo else "daily:")+start.date().isoformat()
    with closing(ledger()) as c:
        claimed = c.execute("INSERT OR IGNORE INTO digests VALUES(?,?,?,?,?,?,?)",
                            (slot,"sending",len(late),len(soon),skipped,int(time.time()),None)).rowcount
        if not claimed:
            previous = c.execute("SELECT status FROM digests WHERE slot=?", (slot,)).fetchone()[0]
            return dict(status="duplicate_suppressed",previous=previous,**counts)
        code = None
        try:
            resp = httpx.post(settings.slack_webhook_url,json=payload(start,late,soon,demo),timeout=15)
            code = resp.status_code
            status = "accepted" if code == 200 and resp.text.strip()=="ok" else "rejected"
        except httpx.HTTPError:
            status = "unconfirmed"
        c.execute("UPDATE digests SET status=?,http_status=?,posted_at=? WHERE slot=?",
                  (status,code,int(time.time()),slot))
        if status!="accepted":
            raise HTTPException(502,"Delivery not confirmed. Check Slack and delivery ledger before retrying.")
        return dict(status=status,slot=slot,**counts)


class DigestRequest(BaseModel):
    mode: Literal["daily","preview"]


def install_reminder_routes(app, auth):
    @app.post("/automation/reminders",dependencies=auth)
    def reminders(body: DigestRequest):
        return dispatch(body.mode,datetime.now(IST))
