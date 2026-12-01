from datetime import timedelta
from sqlalchemy import select, func
from app.db import SessionLocal, Task, utcnow
from app.telegram import send_telegram


def daily_summary() -> dict:
    since = utcnow() - timedelta(hours=24)
    with SessionLocal() as db:
        total = db.scalar(select(func.count(Task.id)).where(Task.created_at >= since)) or 0
        rows = db.execute(
            select(Task.priority, func.count(Task.id))
            .where(Task.created_at >= since)
            .group_by(Task.priority)
        ).all()
    by_priority = {p: c for p, c in rows}
    msg = (
        "Daily summary (last 24h)\n"
        f"Total: {total}\n"
        f"High: {by_priority.get('high', 0)} | "
        f"Medium: {by_priority.get('medium', 0)} | "
        f"Low: {by_priority.get('low', 0)}"
    )
    sent = send_telegram(msg)
    return {"total": total, "by_priority": by_priority, "telegram_sent": sent}
