import os

os.environ["APP_API_KEY"] = "test-key-1234567890abcdef"
os.environ["DATABASE_URL"] = "sqlite:///./test.db"

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.main import app

HEADERS = {"X-API-Key": os.environ["APP_API_KEY"]}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_rejects_missing_key(client):
    r = client.post("/process", json={"text": "hello"})
    assert r.status_code == 401


def test_rejects_wrong_key(client):
    r = client.post("/process", json={"text": "hello"}, headers={"X-API-Key": "nope"})
    assert r.status_code == 401


def test_rejects_empty_and_huge_text(client):
    assert client.post("/process", json={"text": ""}, headers=HEADERS).status_code == 422
    assert client.post("/process", json={"text": "a" * 5000}, headers=HEADERS).status_code == 422


def test_process_high_priority_sends_alert_and_saves(client):
    fake = {"category": "billing", "priority": "high", "summary": "Double charge"}
    with patch("app.main.analyze_text", return_value=fake), \
         patch("app.main.send_telegram") as tg:
        r = client.post("/process", json={"text": "charged twice!"}, headers=HEADERS)
    assert r.status_code == 200
    assert r.json()["priority"] == "high"
    tg.assert_called_once()
    h = client.get("/history?priority=high", headers=HEADERS).json()
    assert any(item["summary"] == "Double charge" for item in h)


def test_daily_summary(client):
    with patch("app.jobs.send_telegram", return_value=True):
        r = client.post("/jobs/daily-summary", headers=HEADERS)
    assert r.status_code == 200
    assert "total" in r.json()


# ---------- email features ----------
from app.rules import decide_level, is_vip, keyword_hit

AI_BASE = {"category": "x", "importance": "medium", "needs_reply_now": False,
           "summary": "s", "suggested_reply": ""}


def test_rules_levels():
    assert decide_level({**AI_BASE}, "a@b.com", "hi", "hello", [], ["urgent"]) == "normal"
    assert decide_level({**AI_BASE, "importance": "high"}, "a@b.com", "hi", "x", [], []) == "important"
    assert decide_level({**AI_BASE}, "boss@corp.com", "hi", "x", ["boss@corp.com"], []) == "important"
    assert decide_level({**AI_BASE, "needs_reply_now": True}, "a@b.com", "hi", "x", [], []) == "urgent"
    assert decide_level({**AI_BASE}, "a@b.com", "URGENT: call me", "x", [], ["urgent"]) == "urgent"
    # keyword in a junk promo does not page you
    assert decide_level({**AI_BASE, "importance": "low"}, "promo@shop.com", "Urgent sale!", "x", [], ["urgent"]) == "normal"


def test_vip_and_keyword_helpers():
    assert is_vip("Bank <alerts@hdfcbank.com>", ["@hdfcbank.com"])
    assert keyword_hit("Interview schedule", "", ["interview"])


EMAIL = {"message_id": "m-1", "sender": "Rahul <rahul@client.com>", "subject": "Need approval today",
         "body": "Please confirm by 5 PM.", "link": "https://mail.google.com/mail/u/0/#inbox/abc"}


def test_process_email_urgent_alert_dedupe_and_no_body_stored(client):
    fake = {"category": "work", "importance": "high", "needs_reply_now": True,
            "summary": "Client wants approval", "suggested_reply": "Will confirm by 4 PM."}
    with patch("app.main.analyze_email", return_value=fake), patch("app.main.send_telegram") as tg:
        r = client.post("/process-email", json=EMAIL, headers=HEADERS)
        assert r.status_code == 200 and r.json()["level"] == "urgent"
        text = tg.call_args[0][0]
        assert "NEEDS REPLY NOW" in text and "Will confirm by 4 PM." in text and EMAIL["link"] in text
        assert "Please confirm by 5 PM" not in text  # body never forwarded
        r2 = client.post("/process-email", json=EMAIL, headers=HEADERS)
        assert r2.json()["duplicate"] is True
        assert tg.call_count == 1
    listing = client.get("/emails?level=urgent", headers=HEADERS).json()
    assert any(i["subject"] == "Need approval today" for i in listing)


def test_process_email_rejects_bad_link_and_missing_key(client):
    bad = {**EMAIL, "message_id": "m-2", "link": "https://evil.example.com/x"}
    assert client.post("/process-email", json=bad, headers=HEADERS).status_code == 422
    assert client.post("/process-email", json=EMAIL).status_code == 401


def test_remind(client):
    with patch("app.main.send_telegram", return_value=True) as tg:
        r = client.post("/remind", json={"sender": "x", "subject": "y", "count": 1}, headers=HEADERS)
    assert r.status_code == 200 and "REMINDER 1/3" in tg.call_args[0][0]
