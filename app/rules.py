from app.config import VIP_SENDERS, URGENT_KEYWORDS


def is_vip(sender: str, vips: list[str] | None = None) -> bool:
    vips = VIP_SENDERS if vips is None else vips
    s = sender.lower()
    return any(v in s for v in vips)


def keyword_hit(subject: str, body: str, keywords: list[str] | None = None) -> bool:
    keywords = URGENT_KEYWORDS if keywords is None else keywords
    hay = f"{subject}\n{body[:1500]}".lower()
    return any(k in hay for k in keywords)


def decide_level(ai: dict, sender: str, subject: str, body: str,
                 vips: list[str] | None = None, keywords: list[str] | None = None) -> str:
    """Rules are the safety net: they do not depend on the AI's judgment.
    urgent    = AI says reply needed now, or a keyword matched (unless AI says it is junk)
    important = AI says high importance, or sender is a VIP
    normal    = everything else (saved, no Telegram ping)
    """
    vip = is_vip(sender, vips)
    junk = ai["importance"] == "low" and not vip
    urgent = ai["needs_reply_now"] or (keyword_hit(subject, body, keywords) and not junk)
    if urgent:
        return "urgent"
    if ai["importance"] == "high" or vip:
        return "important"
    return "normal"
