import secrets
from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from app.config import APP_API_KEY

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_key(key: str | None = Security(api_key_header)):
    if not key or not secrets.compare_digest(key, APP_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def client_ip(request: Request) -> str:
    # Behind Render's proxy the real IP is in X-Forwarded-For
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
