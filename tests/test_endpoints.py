"""End-to-end test of the Flask routes using the test client.

Mocked Groq signal so this test runs without a real API key.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import config
import storage
from app import app


def _setup_db(monkeypatch, tmp_path):
    db_path = str(tmp_path / "test_app.db")
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(storage.config, "DB_PATH", db_path)
    storage.init_db()
    return db_path


def test_root_info(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    r = client.get("/")
    assert r.status_code == 200
    data = r.get_json()
    assert data["service"] == "Provenance Guard"
    assert "submit" in data["endpoints"]


def test_submit_missing_fields(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    r = client.post("/submit", json={})
    assert r.status_code == 400


def test_submit_with_mocked_signals(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    fake_llm = {"score": 0.9, "reasoning": "polished", "raw_response": "{}", "model": "fake"}
    fake_stylo = {
        "score": 0.8,
        "metrics": {"sentence_length_variance": 5.0,
                    "type_token_ratio": 0.5,
                    "punctuation_density": 0.03},
        "metrics_warning": None,
    }
    with patch("app.llm_signal.classify_text", return_value=fake_llm), \
         patch("app.stylometric_signal.analyze_text", return_value=fake_stylo):
        r = client.post("/submit", json={
            "text": "Some polished AI text",
            "creator_id": "user-1",
        })
    assert r.status_code == 200
    data = r.get_json()
    assert "content_id" in data
    assert data["attribution"] == "likely_ai"
    assert data["confidence"] >= 0.70
    assert "Likely AI-generated" in data["label"]


def test_log_endpoint_reflects_submission(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    fake_llm = {"score": 0.1, "reasoning": "human", "raw_response": "{}", "model": "fake"}
    fake_stylo = {"score": 0.1, "metrics": {}, "metrics_warning": None}
    with patch("app.llm_signal.classify_text", return_value=fake_llm), \
         patch("app.stylometric_signal.analyze_text", return_value=fake_stylo):
        r = client.post("/submit", json={
            "text": "honestly so underwhelming lol",
            "creator_id": "user-2",
        })
    content_id = r.get_json()["content_id"]

    log_r = client.get("/log")
    log = log_r.get_json()
    assert log_r.status_code == 200
    assert "entries" in log
    assert any(e["content_id"] == content_id and e["action"] == "classified"
               for e in log["entries"])


def test_appeal_flow(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    fake_llm = {"score": 0.9, "reasoning": "ai", "raw_response": "{}", "model": "fake"}
    fake_stylo = {"score": 0.8, "metrics": {}, "metrics_warning": None}
    with patch("app.llm_signal.classify_text", return_value=fake_llm), \
         patch("app.stylometric_signal.analyze_text", return_value=fake_stylo):
        submit_r = client.post("/submit", json={
            "text": "polished AI text",
            "creator_id": "user-3",
        })
    content_id = submit_r.get_json()["content_id"]

    appeal_r = client.post("/appeal", json={
        "content_id": content_id,
        "creator_reasoning": "I wrote it from personal experience.",
    })
    assert appeal_r.status_code == 200
    assert appeal_r.get_json()["status"] == "under_review"

    # And the audit log should show an appeal_filed entry.
    log = client.get("/log").get_json()
    assert any(e["action"] == "appeal_filed" for e in log["entries"])


def test_appeal_unknown_content_id(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    client = app.test_client()
    r = client.post("/appeal", json={
        "content_id": "does-not-exist",
        "creator_reasoning": "x",
    })
    assert r.status_code == 404