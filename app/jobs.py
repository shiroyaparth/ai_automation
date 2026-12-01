from datetime import timedelta
from sqlalchemy import select, func
from app.db import SessionLocal, Task, EmailRecord, utcnow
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
        erows = db.execute(
            select(EmailRecord.level, func.count(EmailRecord.id))
            .where(EmailRecord.created_at >= since)
            .group_by(EmailRecord.level)
        ).all()
    by_priority = {p: c for p, c in rows}
    emails = {lvl: c for lvl, c in erows}
    msg = (
        "Daily summary (last 24h)\n"
        f"Messages: {total} (high {by_priority.get('high', 0)}, "
        f"medium {by_priority.get('medium', 0)}, low {by_priority.get('low', 0)})\n"
        f"Emails: {sum(emails.values())} (urgent {emails.get('urgent', 0)}, "
        f"important {emails.get('important', 0)}, normal {emails.get('normal', 0)})"
    )
    sent = send_telegram(msg)
    return {"total": total, "by_priority": by_priority, "emails": emails, "telegram_sent": sent}
