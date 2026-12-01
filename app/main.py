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
from app.ai import analyze_text
from app.db import SessionLocal, Task, init_db
from app.jobs import daily_summary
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
