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
