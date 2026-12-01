import os
from dotenv import load_dotenv

load_dotenv()


def _list(name: str, default: str = "") -> list[str]:
    return [x.strip().lower() for x in os.getenv(name, default).split(",") if x.strip()]


GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
APP_API_KEY = os.getenv("APP_API_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./app.db")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
ENABLE_SCHEDULER = os.getenv("ENABLE_SCHEDULER", "false").lower() == "true"

# Email rules. VIP_SENDERS: full addresses or domains, e.g. "boss@company.com,@hdfcbank.com"
VIP_SENDERS = _list("VIP_SENDERS")
URGENT_KEYWORDS = _list(
    "URGENT_KEYWORDS",
    "urgent,asap,interview,overdue,payment failed,deadline,action required,reply needed",
)

if not APP_API_KEY or len(APP_API_KEY) < 16:
    raise RuntimeError("APP_API_KEY must be set and at least 16 characters")
