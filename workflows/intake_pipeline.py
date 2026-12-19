"""BookLeaf lead intake and authenticated webhook endpoints."""
import secrets
from time import perf_counter_ns
from ai.ollama_client import reply_model
from fastapi import Header, HTTPException, Depends
import re
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta

from fastapi import FastAPI

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from loguru import logger

from integrations import reporting

from config import settings
from database.schema import Lead, Conversation, Task, SALES, SUPPORT
from integrations.airtable_client import airtable
from integrations.slack_client import slack
from ai.ollama_client import ollama
from ai.prompt_templates import build_chat_prompt, get_faq_answer
from workflows.routing import classify_intent


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ── BERT pre-warm ──────────────────────────────────────────────────────────────

def _prewarm_embeddings():
    """
    Load all-MiniLM-L6-v2 and encode FAQ embeddings at startup.
    Runs in a thread (asyncio.to_thread) so it doesn't block the event loop.
    Eliminates the 50s cold-start delay on the first real request.
    """
    from ai.embeddings import semantic_router
    semantic_router._ensure_loaded()


# ── Lifespan ───────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("BookLeaf pipeline starting up…")

    # Run all three startup tasks concurrently — total startup time = slowest one
    embed_task = asyncio.create_task(asyncio.to_thread(_prewarm_embeddings))

    ollama_ok = await ollama.health_check()
    if not ollama_ok:
        logger.warning(
            f"Ollama not ready. Model '{settings.ollama_model}' may still be loading. "
            f"Run: ollama pull {settings.ollama_model}"
        )
    else:
        logger.info(f"Ollama ready | model={settings.ollama_model}")

    airtable_ok = await asyncio.to_thread(airtable.health_check)
    if not airtable_ok:
        logger.warning("Airtable connection failed — check API key and Base ID.")
    else:
        logger.info("Airtable connected")

    try:
        await embed_task
        logger.info("Embedding model ready — no cold-start delay on first request.")
    except Exception as e:
        logger.warning(f"BERT pre-warm failed (will load on first request): {e}")

    reporter = asyncio.create_task(reporting.worker())
    try:
        yield
    finally:
        reporter.cancel()
        await asyncio.gather(reporter, return_exceptions=True)

    logger.info("BookLeaf pipeline shutting down…")
    await ollama.close()


# ── FastAPI app ────────────────────────────────────────────────────────────────

app = FastAPI(title="BookLeaf AI Automation", version="2.4.0", lifespan=lifespan)

def require_secret(x_webhook_secret: str = Header(default="")):
    expected = settings.webhook_secret
    if not expected:
        raise HTTPException(503, "Webhook authentication is not configured")
    if not secrets.compare_digest(x_webhook_secret.encode(), expected.encode()):
        raise HTTPException(401, "Invalid webhook credentials")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    cleaned_errors = []
    for error in exc.errors():
        safe_error = dict(error)
        ctx = safe_error.get("ctx")
        if isinstance(ctx, dict):
            safe_ctx = {}
            for key, value in ctx.items():
                if isinstance(value, (str, int, float, bool)) or value is None:
                    safe_ctx[key] = value
                else:
                    safe_ctx[key] = repr(value)
            safe_error["ctx"] = safe_ctx
        cleaned_errors.append(safe_error)
    return JSONResponse(status_code=422, content={"error": "Invalid input", "details": cleaned_errors})


async def run_blocking(func, *args):
    return await asyncio.to_thread(func, *args)


# ── Models ─────────────────────────────────────────────────────────────────────

class IncomingMessage(BaseModel):
    name: str
    email: str
    message: str
    phone: str = ""
    source: str = "Webhook"
    # The local UI supplies its own history so a typed email cannot retrieve CRM messages.
    session_turns: list[tuple[str, str]] | None = None

    @field_validator("message", "name")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field cannot be blank")
        return value.strip()

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError(f"Invalid email address: '{v}'")
        return v


class PipelineResponse(BaseModel):
    model_config = {"protected_namespaces": ("model_validate", "model_dump")}
    status: str
    intent: str
    response: str
    lead_id: str = ""
    latency_ms: int = 0
    total_processing_ms: int = 0
    model_used: str = ""
    metrics_saved: bool = False
    submission_ref: str = ""
    task_id: str = ""
    slack_state: str = ""


# ── Helpers ────────────────────────────────────────────────────────────────────

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def _due_date(days: int = 1, *, now: datetime | None = None) -> str:
    """Return the end of the target Indian business date in Airtable's UTC format."""
    local = datetime.now(IST) if now is None else now.astimezone(IST)
    deadline = (local + timedelta(days=days)).replace(
        hour=23, minute=59, second=0, microsecond=0
    )
    return deadline.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


async def handle_faq(message: str, name: str, history: list[dict]) -> tuple[str, int]:
    fast = get_faq_answer(message)
    if fast:
        return fast, 0
    system, prompt = build_chat_prompt(message, lead_name=name, conversation_history=history)
    response, latency = await ollama.generate(prompt, system_prompt=system)
    return response or "Temporary issue. Please try again.", latency


async def handle_escalate(
    name: str, email: str, message: str, lead_id: str, *, defer_slack=False
) -> tuple[str, int]:
    """
    Notify Slack and record a same-day task.
    Previously only sent Slack notification — task was never created.
    """
    notified = False
    try:
        if not defer_slack:
            notified = await slack.notify_escalation(name, email, message)
    except Exception as e:
        logger.error(f"Slack escalation error (non-fatal): {e}")

    recorded = None
    task = Task(
        title=f"Escalation: Follow up with {name}",
        owner=SUPPORT,
        due_date=_due_date(days=0),  # due today
       # priority="Urgent",
        status="Todo",
        related_lead=lead_id,
        task_type="Follow-up",
    )
    try:
        recorded = await run_blocking(airtable.create_task, task)
    except Exception as e:
        logger.error(f"create_task (escalation) failed (non-fatal): {e}")

    if not (notified or recorded):
        raise HTTPException(503, "Unable to notify the team. Please try again later.")
    outcome = "pending" if defer_slack else ("sent" if notified else ("failed" if slack.webhook_url else "disabled"))
    return f"Hi {name}, your request has been forwarded to our team.", 0, (recorded or {}).get("id",""), outcome


# ── Core pipeline ──────────────────────────────────────────────────────────────

async def run_pipeline(payload: IncomingMessage, *, mail_job=False, mail_id="") -> dict:
    """
    End-to-end pipeline. No health_check() here — checked once at startup.
    Tasks now created automatically for Escalate and LeadQualify intents.
    """

    started = perf_counter_ns()
    ref = ""
    details = None
    if isinstance(payload, N8nMessage) and payload.message.startswith("BL-"):
        details = await run_blocking(author.claim, payload)
        if details:
            ref = payload.message
            payload = payload.model_copy(update=dict(message=details["message"], source="Form", session_turns=[]))
    # 1. Upsert lead
    lead = Lead(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        source=payload.source,
    )
    lead_record = await run_blocking(airtable.upsert_lead, lead)
    lead_id = lead_record.get("id", "")
    
    # 2. Fetch last 2 turns of conversation history (reduced from 4 to halve token count)
    raw_history: list = []
    try:
        if payload.session_turns is None:
            raw_history = await run_blocking(airtable.get_conversation_history, payload.email)
    except Exception as e:
        logger.warning(f"History fetch failed (non-fatal): {e}")

    conversation_history = [
        {
            "user":      r["fields"].get("UserMessage", ""),
            "assistant": r["fields"].get("AIResponse", ""),
        }
        for r in raw_history
        if r.get("fields")
    ][-2:]  # only last 2 turns — halves context token count vs previous 4 turns

    # 3. Classify intent
    if payload.session_turns is not None:
        conversation_history = [
            {"user": user, "assistant": answer} for user, answer in payload.session_turns[-2:]
        ]
    intent, method = await classify_intent(payload.message)
    logger.info(f"Intent={intent} | method={method} | email={payload.email}")

    # Do not attribute a classifier call to a fixed response.
    reply_model.set("No LLM - escalation" if intent == "Escalate" else
                    "No LLM - saved FAQ" if intent == "FAQ" else "Model unavailable")
    if details and details["category"] == "Complaint":
        intent, method = "Escalate", "author_complaint"
        reply_model.set("No LLM - escalation")
    task_id = slack_state = ""
    # 4. Route to handler
    if intent == "FAQ":
        if mail_job and not get_faq_answer(payload.message):
            response, latency = await author_question(ollama, payload.message, "Unknown")
        else:
            response, latency = await handle_faq(
                payload.message, payload.name, conversation_history
            )

    elif intent == "Escalate":
        response, latency, task_id, slack_state = await handle_escalate(
            payload.name, payload.email, payload.message, lead_id, defer_slack=mail_job
        )

    else:
        # LeadQualify or Unknown — LLM generates response
        system, prompt = build_chat_prompt(
            payload.message, payload.name,
            conversation_history=conversation_history,
        )
        if mail_job:
            response, latency = await author_question(ollama, payload.message, intent)
        else:
            response, latency = await ollama.generate(prompt, system_prompt=system)
            response = response or "Temporary issue. Please try again."

        # FIX: Create a sales follow-up task for qualified leads
        if intent == "LeadQualify":
            task = Task(
                title=f"Qualify lead: {payload.name}",
                owner=SALES,
                due_date=_due_date(days=1),  # due tomorrow
               # priority="Medium",
                status="Todo",
                related_lead=lead_id,
                task_type="Call",
            )
            try:
                task_id = (await run_blocking(airtable.create_task, task)).get("id", "")
            except Exception as e:
                logger.error(f"create_task (LeadQualify) failed (non-fatal): {e}")

            if task_id and not mail_job:
                sent = await slack.notify_sales(payload.name, task_id)
                slack_state = "sent" if sent else "failed"

    if mail_job and intent == "Escalate":
        response = "Thank you for reaching out. We have forwarded your request to the team for review."

    # 5. Log conversation
    conv = Conversation(
        lead_id=lead_id,
        lead_email=payload.email,
        user_message=author.describe(ref, details) if details else payload.message,
        ai_response=response,
        intent=intent,
        model_used=reply_model.get(),
        latency_ms=latency,
    )
    conversation_id = ""
    try:
        logged = await run_blocking(airtable.log_conversation, conv)
        conversation_id = logged.get("id", "")
        await run_blocking(reporting.remember, conversation_id, payload.source, slack_state, task_id, mail_id)
    except Exception as e:
        logger.error("Conversation logging or reporting metadata failed")
    # The measurement ends after saving the reply and local metadata.
    # Persisting the measurement itself and asynchronous delivery are outside it.
    total_ms = max(latency, (perf_counter_ns() - started + 999999) // 1000000)
    saved = False
    if conversation_id:
        try:
            updated = await run_blocking(airtable.conversations_table.update, conversation_id,
                                         {"TotalProcessingMs": total_ms})
            saved = updated["fields"].get("TotalProcessingMs") == total_ms
        except Exception:
            logger.warning("Could not persist processing time for {}", conversation_id)
    reporting.request_sync()

    return {
        "status":     "ok",
        "intent":     intent,
        "response":   response,
        "lead_id":    lead_id,
        "latency_ms": latency,
        "model_used": conv.model_used,
        "total_processing_ms": total_ms,
        "metrics_saved": saved,
        "submission_ref": ref if conversation_id else "",
        "task_id": task_id,
        "slack_state": slack_state,
    }


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {"service": "BookLeaf AI Automation", "status": "running", "version": "2.4.0"}


@app.get("/health")
async def health():
    airtable_ok = await run_blocking(airtable.health_check)
    ollama_ok   = await ollama.health_check()
    return {
        "status":   "ok" if (airtable_ok and ollama_ok) else "degraded",
        "airtable": airtable_ok,
        "ollama":   ollama_ok,
    }


class GmailMessage(IncomingMessage):
    name: str = "Gmail User"


class N8nMessage(IncomingMessage):
    name: str = "User"


async def deliver(data: IncomingMessage):
    try:
        return await run_pipeline(data)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Intake failed: {}", type(exc).__name__)
        raise HTTPException(503, "Intake unavailable. Please try again later.") from exc


auth = [Depends(require_secret)]


@app.post("/webhook/incoming", response_model=PipelineResponse, dependencies=auth)
async def webhook_incoming(data: IncomingMessage):
    return await deliver(data)


@app.post("/webhook/gmail", response_model=PipelineResponse, dependencies=auth)
async def webhook_gmail(data: GmailMessage):
    return await deliver(data.model_copy(update={"source": "Gmail", "phone": ""}))


@app.post("/webhook/n8n", response_model=PipelineResponse, dependencies=auth)
async def webhook_n8n(data: N8nMessage):
    return await deliver(data)


# The n8n mail workflow owns the Slack step for email jobs.
from workflows.mail_automation import install_mail_routes, author_question

install_mail_routes(app, auth, IncomingMessage, run_pipeline)

from workflows.reminders import install_reminder_routes
install_reminder_routes(app, auth)

from workflows import author
app.include_router(author.router)
