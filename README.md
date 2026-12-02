README
 · MD


# AI Email Triage & Automation
 
An AI-powered automation backend that reads your incoming messages and emails, decides what matters, and alerts you on Telegram. Urgent emails arrive with a drafted reply and a direct Gmail link, so you only open the mail that needs you.
 
Built with Python, FastAPI, Groq (LLM), Postgres, Telegram, Google Apps Script, and GitHub Actions. Runs entirely on free tiers.
 
---
 
## Features
 
- **Email triage:** classifies every email as `urgent`, `important`, or `normal`.
- **Telegram alerts:** urgent and important emails ping your phone with sender, subject, summary, and a Gmail link.
- **Drafted replies:** urgent emails include a suggested reply. The system never sends email on its own.
- **Unread reminders:** an urgent email you haven't opened triggers reminders after 15, 30, and 60 minutes.
- **Your rules, not just AI:** VIP senders and urgent keywords act as a safety net that does not depend on the model.
- **Message API:** a general `/process` endpoint classifies any text (tickets, form submissions, etc.).
- **History and stats:** every result is stored in Postgres and available through the API.
- **Daily summary:** a Telegram report every morning at 9:00 AM IST.
- **Automated pipeline:** tests run on every push, and Render deploys automatically.
---
 
## Architecture
 
```
Gmail inbox
   |  (Google Apps Script checks every 2-5 min)
   v
FastAPI backend on Render  <--- API key + rate limit + validation
   |-- Groq LLM  -> category, importance, needs-reply, summary, draft reply
   |-- Rules     -> VIP senders + urgent keywords  -> final level
   |-- Postgres (Neon) -> stores metadata and summaries (never email bodies)
   '-- Telegram  -> alert for urgent / important emails
 
GitHub Actions
   |-- CI: pytest on every push
   |-- Daily 9:00 AM IST -> /jobs/daily-summary
   '-- Every 14 min      -> /health (keeps the free host awake)
```
 
---
 
## How the levels work
 
| Level | Triggered by | What you get |
|---|---|---|
| **urgent** | AI says a person needs a reply now, or an urgent keyword matched | Alert with summary, suggested reply, Gmail link, and reminders |
| **important** | AI rates it high importance, or the sender is a VIP | Alert with summary and Gmail link |
| **normal** | Everything else (newsletters, promos, receipts) | Saved silently, no alert |
 
A keyword match inside a low-importance promotional email does not page you.
 
---
 
## Tech stack
 
| Layer | Tool |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn |
| AI | Groq API (model set by `GROQ_MODEL`) |
| Database | Neon Postgres (SQLite locally), SQLAlchemy |
| Alerts | Telegram Bot API |
| Email intake | Google Apps Script (`gmail/Code.gs`) |
| Hosting | Render (free web service) |
| CI/CD and scheduling | GitHub Actions |
| Security | API key auth, slowapi rate limiting, Pydantic validation |
 
---
 
## API endpoints
 
All endpoints except `/health` require the header `X-API-Key: <APP_API_KEY>`.
 
| Method | Path | Purpose | Rate limit |
|---|---|---|---|
| GET | `/health` | Liveness check | none |
| POST | `/process` | Classify any text | 10/min |
| GET | `/history` | List past `/process` results (`limit`, `priority`) | 30/min |
| POST | `/process-email` | Triage one email (deduplicated by `message_id`) | 20/min |
| GET | `/emails` | List triaged emails (`limit`, `level`) | 30/min |
| POST | `/remind` | Send an unread-urgent-email reminder | 30/min |
| POST | `/jobs/daily-summary` | Send the daily Telegram summary | 5/min |
 
Example:
 
```bash
curl -X POST https://YOUR-APP.onrender.com/process-email \
  -H "X-API-Key: $APP_API_KEY" -H "Content-Type: application/json" \
  -d '{"message_id":"demo-1","sender":"Rahul <rahul@client.com>","subject":"Need approval today","body":"Please confirm by 5 PM."}'
```
 
---
 
## Configuration
 
Set these as environment variables (locally in `.env`, in production on Render). Never commit real values.
 
| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | yes | Groq API key |
| `GROQ_MODEL` | no | Model name (default `openai/gpt-oss-20b`). Groq retires models over time, so check their model list if the AI call returns `NotFoundError` |
| `APP_API_KEY` | yes | Your own secret, at least 16 characters |
| `DATABASE_URL` | yes in prod | Postgres URL, ending in `?sslmode=require` for Neon. Defaults to local SQLite |
| `TELEGRAM_BOT_TOKEN` | yes | Token from @BotFather |
| `TELEGRAM_CHAT_ID` | yes | Your chat ID |
| `VIP_SENDERS` | no | Comma-separated addresses or domains, e.g. `boss@company.com,@yourbank.com` |
| `URGENT_KEYWORDS` | no | Comma-separated keywords. Default: `urgent,asap,interview,overdue,payment failed,deadline,action required,reply needed` |
| `ALLOWED_ORIGINS` | no | Comma-separated CORS origins |
| `ENABLE_SCHEDULER` | no | `true` runs the daily job inside the app (not for Render free) |
 
---
 
## Setup
 
### 1. Run locally (optional)
 
```bash
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # then fill in your values
uvicorn app.main:app --reload
pytest -q
```
 
### 2. Create the services
 
1. **Groq:** create an API key at console.groq.com.
2. **Telegram:** message @BotFather, send `/newbot`, copy the token. Message your bot once, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. **Neon:** create a project at neon.tech and copy the connection string.
4. **App key:** `python -c "import secrets; print(secrets.token_urlsafe(32))"`
### 3. Deploy
 
1. Push the repo to GitHub. CI should turn green.
2. On Render: **New > Blueprint**, select the repo, and enter the secrets.
3. Set Auto-Deploy to **After CI Checks Pass**.
4. Add GitHub Actions secrets `APP_URL` (no trailing slash) and `APP_API_KEY`.
### 4. Connect Gmail
 
1. Open script.google.com, create a project, and paste `gmail/Code.gs`.
2. Update `BASE` at the top of the file to your Render URL.
3. Add the script property `APP_API_KEY` (Project Settings > Script properties).
4. Run `checkEmails` once and approve the permissions.
5. Add a time-driven trigger: `checkEmails`, every 2 to 5 minutes.
The script processes unread Primary-tab emails from the last day, labels each one `AI-processed`, and leaves it unread so you still see it in your inbox.
 
---
 
## Security
 
- API key authentication with constant-time comparison
- Per-IP rate limits on every endpoint
- Strict input validation (length limits, Gmail-only link pattern)
- Prompt-injection hardening: untrusted text is delimited and treated as data, and model output is validated before use
- Email bodies are **never stored** and never sent to Telegram
- Secrets live only in environment variables and are excluded by `.gitignore`
- API docs are disabled in production, and CORS is restricted
- Dependency audit (`pip-audit`) in CI
**Privacy note:** email text is sent to the Groq API for analysis. Review Groq's data policy before connecting a mailbox with sensitive content.
 
---
 
## Project structure
 
```
app/
  main.py        FastAPI app and endpoints
  ai.py          LLM prompts and output validation
  rules.py       VIP / keyword level logic
  db.py          SQLAlchemy models (tasks, emails)
  security.py    API key auth, client IP
  telegram.py    Telegram sender
  jobs.py        Daily summary
  config.py      Environment settings
gmail/Code.gs    Google Apps Script email intake
tests/           pytest suite (AI and Telegram mocked)
.github/workflows/
  ci.yml         Tests on every push
  cron.yml       Daily summary and keep-alive
render.yaml      Render blueprint
```
 
---
 
## Testing
 
```bash
pytest -q
```
 
The tests mock the AI and Telegram, so they run offline with no keys. They cover authentication, validation, level rules, deduplication, alert content (including that the body is never forwarded), and reminders.
 
---
 
## Troubleshooting
 
| Symptom | Likely cause and fix |
|---|---|
| `502 AI service unavailable` | Check Render logs for `ERROR AI call failed:`. `NotFoundError` means the model was retired, so update `GROQ_MODEL`. `AuthenticationError` means a bad `GROQ_API_KEY` |
| `401 Unauthorized` | Key mismatch between the client and `APP_API_KEY` on Render |
| `404` on a new endpoint | Render has not deployed the latest commit yet. Check CI and Render Events |
| No Telegram message | Check token and chat ID, and make sure you messaged the bot first |
| First request is slow | The free host was asleep. Allow 30 to 60 seconds |
| Gmail emails skipped | The email must be unread, in the Primary tab, from the last day, and not from you |
| Render "no open ports detected" | Temporary startup timeout. Use **Manual Deploy > Deploy latest commit** |
 
---
 
## Known limitations
 
- Alerts arrive within the polling interval (2 to 5 minutes), not instantly.
- Each Gmail thread is processed once, so a later reply in the same thread does not trigger a new alert.
- The AI can misjudge importance, so use `VIP_SENDERS` and `URGENT_KEYWORDS` for the senders and topics you care about most.
- GitHub pauses scheduled workflows after 60 days without repository activity.
- Apps Script requires the broad Gmail permission. This code only reads mail and adds a label.
---
 
## Roadmap
 
- Hourly digest for important (non-urgent) emails
- Web dashboard for history and stats
- Instant alerts using Gmail push notifications
- Per-thread reprocessing when a new reply arrives
- Support for additional intake sources (web forms, webhooks)
