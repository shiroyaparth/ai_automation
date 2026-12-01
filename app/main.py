import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select

from app import config
from app.ai import analyze_text, analyze_email
from app.db import SessionLocal, Task, EmailRecord, init_db
from app.jobs import daily_summary
from app.rules import decide_level
from app.security import client_ip, verify_key
from app.telegram import send_telegram

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("app")

limiter = Limiter(key_func=client_ip)
scheduler = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scheduler
    init_db()
    if config.ENABLE_SCHEDULER:
        from apscheduler.schedulers.background import BackgroundScheduler
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(daily_summary, "cron", hour=3, minute=30)  # 09:00 IST
        scheduler.start()
        log.info("Scheduler started")
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(title="AI Automation", docs_url=None, redoc_url=None, lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["X-API-Key", "Content-Type"],
)


class TaskIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class EmailIn(BaseModel):
    message_id: str = Field(min_length=1, max_length=200)
    sender: str = Field(min_length=1, max_length=300)
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=8000)
    link: str | None = Field(default=None, max_length=500, pattern=r"^https://mail\.google\.com/")


class RemindIn(BaseModel):
    sender: str = Field(max_length=300)
    subject: str = Field(default="", max_length=300)
    link: str | None = Field(default=None, max_length=500, pattern=r"^https://mail\.google\.com/")
    count: int = Field(ge=1, le=5)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/process", dependencies=[Depends(verify_key)])
@limiter.limit("10/minute")
def process(request: Request, task: TaskIn):
    rid = uuid.uuid4().hex[:8]
    try:
        result = analyze_text(task.text)
    except (json.JSONDecodeError, KeyError, AttributeError):
        log.warning("[%s] AI returned invalid output", rid)
        raise HTTPException(502, "AI returned invalid output")
    except Exception as e:
        log.error("[%s] AI call failed: %s", rid, type(e).__name__)
        raise HTTPException(502, "AI service unavailable")

    with SessionLocal() as db:
        row = Task(text=task.text, **result)
        db.add(row)
        db.commit()
        db.refresh(row)
        task_id = row.id

    if result["priority"] == "high":
        send_telegram(
            f"HIGH PRIORITY #{task_id}\n[{result['category']}] {result['summary']}"
        )
    log.info("[%s] processed task %s priority=%s", rid, task_id, result["priority"])
    return {"id": task_id, **result}


@app.get("/history", dependencies=[Depends(verify_key)])
@limiter.limit("30/minute")
def history(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    priority: str | None = Query(None, pattern="^(low|medium|high)$"),
):
    stmt = select(Task).order_by(Task.created_at.desc()).limit(limit)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    with SessionLocal() as db:
        rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "created_at": r.created_at.isoformat(),
            "category": r.category,
            "priority": r.priority,
            "summary": r.summary,
        }
        for r in rows
    ]


@app.post("/jobs/daily-summary", dependencies=[Depends(verify_key)])
@limiter.limit("5/minute")
def run_daily_summary(request: Request):
    return daily_summary()


def _email_alert(level: str, e: EmailIn, ai: dict) -> str:
    link = f"\nOpen: {e.link}" if e.link else ""
    if level == "urgent":
        reply = f"\n\nSuggested reply:\n{ai['suggested_reply']}" if ai["suggested_reply"] else ""
        return (f"\U0001F6A8 NEEDS REPLY NOW\nFrom: {e.sender}\nSubject: {e.subject}\n"
                f"Summary: {ai['summary']}{reply}\n{link}")
    return (f"\U0001F4E7 IMPORTANT EMAIL\nFrom: {e.sender}\nSubject: {e.subject}\n"
            f"Summary: {ai['summary']}\nCategory: {ai['category']}{link}")


@app.post("/process-email", dependencies=[Depends(verify_key)])
@limiter.limit("20/minute")
def process_email(request: Request, email: EmailIn):
    rid = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        existing = db.scalar(select(EmailRecord).where(EmailRecord.message_id == email.message_id))
        if existing:
            return {"id": existing.id, "level": existing.level, "duplicate": True}
    try:
        ai = analyze_email(email.sender, email.subject, email.body)
    except (json.JSONDecodeError, KeyError, AttributeError):
        log.warning("[%s] AI returned invalid email output", rid)
        raise HTTPException(502, "AI returned invalid output")
    except Exception as e:
        log.error("[%s] AI email call failed: %s", rid, type(e).__name__)
        raise HTTPException(502, "AI service unavailable")

    level = decide_level(ai, email.sender, email.subject, email.body)
    with SessionLocal() as db:
        row = EmailRecord(
            message_id=email.message_id, sender=email.sender, subject=email.subject,
            category=ai["category"], importance=ai["importance"], level=level,
            summary=ai["summary"],
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        row_id = row.id

    if level in ("urgent", "important"):
        send_telegram(_email_alert(level, email, ai))
    log.info("[%s] email %s level=%s", rid, row_id, level)
    return {"id": row_id, "level": level, "category": ai["category"], "summary": ai["summary"],
            "suggested_reply": ai["suggested_reply"], "duplicate": False}


@app.post("/remind", dependencies=[Depends(verify_key)])
@limiter.limit("30/minute")
def remind(request: Request, r: RemindIn):
    link = f"\nOpen: {r.link}" if r.link else ""
    ok = send_telegram(
        f"\u23F0 REMINDER {r.count}/3: urgent email still unread\n"
        f"From: {r.sender}\nSubject: {r.subject}{link}"
    )
    return {"sent": ok}


@app.get("/emails", dependencies=[Depends(verify_key)])
@limiter.limit("30/minute")
def emails(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    level: str | None = Query(None, pattern="^(normal|important|urgent)$"),
):
    stmt = select(EmailRecord).order_by(EmailRecord.created_at.desc()).limit(limit)
    if level:
        stmt = stmt.where(EmailRecord.level == level)
    with SessionLocal() as db:
        rows = db.scalars(stmt).all()
    return [
        {"id": r.id, "created_at": r.created_at.isoformat(), "sender": r.sender,
         "subject": r.subject, "level": r.level, "category": r.category, "summary": r.summary}
        for r in rows
    ]
