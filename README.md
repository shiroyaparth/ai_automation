# AI Automation Agent

FastAPI backend that classifies and summarizes incoming messages with an LLM (Groq),
stores results in Postgres/SQLite, alerts high-priority items on Telegram, and runs a daily summary job.

## Architecture
Client -> FastAPI (API key + rate limit + validation) -> Groq AI -> DB -> Telegram alert
GitHub Actions cron -> /jobs/daily-summary (daily) and /health (keep-alive)

## Run locally
    python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env    # fill in keys
    uvicorn app.main:app --reload
    pytest -q

## Try it
    curl -X POST http://localhost:8000/process \
      -H "X-API-Key: $APP_API_KEY" -H "Content-Type: application/json" \
      -d '{"text":"I was charged twice, fix this now!"}'
    curl http://localhost:8000/history -H "X-API-Key: $APP_API_KEY"

## Security
API key auth (constant-time compare), per-IP rate limits, Pydantic input limits, prompt-injection
hardening + output validation, restricted CORS, no secrets in git, docs disabled, dependency audit in CI.

## Deploy (Render + Neon)
Set env vars on Render (see render.yaml), use a Neon Postgres DATABASE_URL,
and add GitHub secrets APP_URL and APP_API_KEY for the cron workflow.
