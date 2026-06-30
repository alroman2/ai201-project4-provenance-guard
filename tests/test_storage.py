"""Tests for the storage layer using an in-memory-style temp DB.

We override config.DB_PATH to a tempfile location for isolation.
"""
from __future__ import annotations

import os
import tempfile

import config
import storage


def _setup_tmp_db(monkeypatch, tmp_path):
    db_path = str(tmp_path / "test_audit_log.db")
    monkeypatch.setattr(config, "DB_PATH", db_path)
    # storage imports config at module level, so update the attribute on the
    # module too.
    monkeypatch.setattr(storage.config, "DB_PATH", db_path)
    storage.init_db()
    return db_path


def test_init_db_idempotent(monkeypatch, tmp_path):
    _setup_tmp_db(monkeypatch, tmp_path)
    # Calling again should not raise.
    storage.init_db()


def test_insert_and_get_submission(monkeypatch, tmp_path):
    _setup_tmp_db(monkeypatch, tmp_path)
    content_id = storage.insert_submission(
        creator_id="u1",
        text="hello",
        attribution="uncertain",
        confidence=0.55,
        llm_score=0.6,
        stylometric_score=0.5,
        metrics={"sentence_length_variance": 10.0},
        label_text="some label",
    )
    got = storage.get_submission(content_id)
    assert got is not None
    assert got["creator_id"] == "u1"
    assert got["attribution"] == "uncertain"
    assert got["status"] == "classified"


def test_audit_log_roundtrip(monkeypatch, tmp_path):
    _setup_tmp_db(monkeypatch, tmp_path)
    storage.insert_audit_entry(
        content_id="cid",
        creator_id="u1",
        action="classified",
        attribution="likely_ai",
        confidence=0.78,
        llm_score=0.81,
        stylometric_score=0.73,
        status="classified",
    )
    entries = storage.get_recent_log(limit=10)
    assert len(entries) == 1
    assert entries[0]["action"] == "classified"
    assert entries[0]["content_id"] == "cid"


def test_appeal_updates_status(monkeypatch, tmp_path):
    _setup_tmp_db(monkeypatch, tmp_path)
    content_id = storage.insert_submission(
        creator_id="u1",
        text="hello",
        attribution="likely_ai",
        confidence=0.78,
        llm_score=0.81,
        stylometric_score=0.73,
        metrics=None,
        label_text="lbl",
    )
    appeal_id = storage.insert_appeal(
        content_id=content_id,
        creator_reasoning="I wrote it myself.",
    )
    got = storage.get_submission(content_id)
    assert got["status"] == "under_review"
    assert appeal_id


def test_appeal_unknown_content_id_raises(monkeypatch, tmp_path):
    _setup_tmp_db(monkeypatch, tmp_path)
    try:
        storage.insert_appeal(
            content_id="nonexistent",
            creator_reasoning="x",
        )
    except KeyError:
        return
    assert False, "expected KeyError"